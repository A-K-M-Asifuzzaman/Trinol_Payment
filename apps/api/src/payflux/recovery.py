"""Purpose-bound account actions; email content stays encrypted until delivery."""

import json
import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import EmailStr, Field, field_validator
from sqlalchemy import select, update
from starlette.concurrency import run_in_threadpool

from payflux.auth import DB, auth_limit, digest, hasher
from payflux.models import AuditLog, EmailJob, User, UserAction, UserSession, now
from payflux.privacy import encrypt
from payflux.schemas import Credentials, Input

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class ActionRequest(Input):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        return value.lower()


class ActionToken(Input):
    token: str = Field(min_length=32, max_length=256)


class ResetPassword(ActionToken):
    password: str

    @field_validator("password", mode="wrap")
    @classmethod
    def preserve_password(cls, value: str, handler: object) -> str:
        return Credentials.preserve_password(value, handler)


@router.post("/{purpose}/request", status_code=202, dependencies=[Depends(auth_limit)])
async def request_action(
    purpose: Literal["reset", "verify"], data: ActionRequest, db: DB
) -> dict[str, str]:
    user = await db.scalar(select(User).where(User.email == str(data.email)).with_for_update())
    if user and (purpose == "reset" or user.email_verified_at is None):
        recent = await db.scalar(
            select(UserAction.id)
            .where(
                UserAction.user_id == user.id,
                UserAction.purpose == purpose,
                UserAction.created_at > now() - timedelta(minutes=2),
            )
            .limit(1)
        )
        if recent is None:
            token = secrets.token_urlsafe(48)
            action = UserAction(
                user_id=user.id,
                purpose=purpose,
                token_hash=digest(token),
                expires_at=now() + timedelta(minutes=30),
            )
            db.add(action)
            await db.flush()
            # Deliver a code, not a URL containing a credential in server/proxy logs.
            body = (
                f"Trinol Payment {purpose} code (expires in 30 minutes):\n\n{token}\n\n"
                "If you did not request this, ignore this message."
            )
            db.add(
                EmailJob(
                    action_id=action.id,
                    payload_encrypted=encrypt(
                        json.dumps(
                            {
                                "to": user.email,
                                "subject": f"Trinol Payment: {purpose}",
                                "body": body,
                            }
                        )
                    ),
                )
            )
            await db.commit()
    return {"message": "If eligible, an email will be sent. Check your inbox for a code."}


async def consume_action(db: DB, token: str, purpose: str) -> tuple[User, UserAction]:
    action = await db.scalar(select(UserAction).where(UserAction.token_hash == digest(token)))
    if action is None:
        raise HTTPException(400, "ACTION_INVALID")
    user = await db.scalar(select(User).where(User.id == action.user_id).with_for_update())
    await db.refresh(action)
    if user is None or action.purpose != purpose or action.used_at or action.expires_at <= now():
        raise HTTPException(400, "ACTION_INVALID")
    action.used_at = now()
    # A reset invalidates all outstanding reset codes, including already delivered ones.
    await db.execute(
        update(UserAction)
        .where(
            UserAction.user_id == user.id,
            UserAction.purpose == purpose,
            UserAction.used_at.is_(None),
        )
        .values(used_at=now())
    )
    db.add(AuditLog(actor_id=user.id, action=f"auth.{purpose}", resource_id=user.id))
    return user, action


@router.post("/reset/confirm", status_code=204, dependencies=[Depends(auth_limit)])
async def reset_password(data: ResetPassword, db: DB) -> None:
    password_hash = await run_in_threadpool(hasher.hash, data.password)
    user, _ = await consume_action(db, data.token, "reset")
    user.password_hash = password_hash
    await db.execute(
        update(UserSession).where(UserSession.user_id == user.id).values(revoked_at=now())
    )
    await db.commit()


@router.post("/verify/confirm", status_code=204, dependencies=[Depends(auth_limit)])
async def verify_email(data: ActionToken, db: DB) -> None:
    user, _ = await consume_action(db, data.token, "verify")
    user.email_verified_at = now()
    await db.commit()
