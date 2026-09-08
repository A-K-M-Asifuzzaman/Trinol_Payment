"""Run with python -m payflux.email_worker; no payloads or SMTP errors in logs."""

import asyncio
import json
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from payflux.config import settings
from payflux.db import session_factory
from payflux.models import EmailJob, UserAction, now
from payflux.privacy import decrypt


def deliver(payload: str) -> None:
    if not settings.smtp_host:
        raise RuntimeError("SMTP_NOT_CONFIGURED")
    if not settings.smtp_starttls and settings.smtp_host not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("SMTP_TLS_REQUIRED")
    data = json.loads(payload)
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = (
        settings.smtp_from,
        data["to"],
        data["subject"],
    )
    message.set_content(data["body"])
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_username and settings.smtp_password:
            smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


async def process_one(db: AsyncSession) -> bool:
    # ponytail: hold one job row during bounded SMTP I/O; lease jobs if mail volume grows.
    job = await db.scalar(
        select(EmailJob)
        .where(EmailJob.finished_at.is_(None), EmailJob.available_at <= now())
        .order_by(EmailJob.available_at)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if job is None:
        return False
    action = await db.get(UserAction, job.action_id)
    if action is None or action.used_at or action.expires_at <= now():
        job.finished_at, job.payload_encrypted = now(), None
    else:
        job.attempts += 1
        try:
            assert job.payload_encrypted
            await run_in_threadpool(deliver, decrypt(job.payload_encrypted))
        except (OSError, smtplib.SMTPException, RuntimeError):
            job.available_at = now() + timedelta(seconds=min(30 * 2 ** min(job.attempts, 8), 600))
        else:
            job.finished_at, job.payload_encrypted = now(), None
    await db.commit()
    return True


async def main() -> None:
    while True:
        async with session_factory() as db:
            processed = await process_one(db)
        if not processed:
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
