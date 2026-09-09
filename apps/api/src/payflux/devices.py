import base64
import binascii
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from payflux.auth import DB, Actor, digest, limit_requests
from payflux.config import settings
from payflux.models import (
    Application,
    AuditLog,
    Device,
    DeviceHeartbeat,
    DeviceNonce,
    DevicePairing,
    DeviceReceiver,
    OutboxEvent,
    ReceiverAccount,
    now,
)
from payflux.permissions import require_capability
from payflux.schemas import Input
from payflux.tenancy import membership

router = APIRouter(prefix="/api/v1", tags=["Device bridge"])


class PairingInput(Input):
    receiver_id: UUID


class PairInput(Input):
    pairing_id: UUID
    token: str = Field(min_length=32, max_length=128)
    installation_id: UUID
    device_uuid: UUID
    public_key: str = Field(min_length=64, max_length=512)
    signature: str = Field(min_length=64, max_length=256)
    label: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    app_version: str = Field(min_length=1, max_length=40)


class Heartbeat(Input):
    queue_depth: int = Field(strict=True, ge=0, le=100000)
    background_ready: bool = Field(strict=True)
    parser_version: str = Field(min_length=1, max_length=40)
    app_version: str = Field(min_length=1, max_length=40)


class DeviceOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    label: str
    model: str
    app_version: str
    status: str
    last_seen_at: datetime | None
    clock_drift_seconds: int | None
    queue_depth: int
    background_ready: bool
    parser_version: str | None


class PairedDeviceOutput(DeviceOutput):
    receiver_id: UUID
    provider: str
    environment: str


def decode64(value: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(401, "DEVICE_SIGNATURE_INVALID") from exc


def public_key(value: str) -> ec.EllipticCurvePublicKey:
    try:
        key = serialization.load_der_public_key(decode64(value))
    except ValueError as exc:
        raise HTTPException(401, "DEVICE_SIGNATURE_INVALID") from exc
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise HTTPException(401, "DEVICE_SIGNATURE_INVALID")
    return key


def verify(key: ec.EllipticCurvePublicKey, signature: str, payload: bytes) -> None:
    try:
        key.verify(decode64(signature), payload, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as exc:
        raise HTTPException(401, "DEVICE_SIGNATURE_INVALID") from exc


def pairing_message(
    pairing_id: UUID, challenge: str, installation_id: UUID, device_uuid: UUID, fingerprint: str
) -> bytes:
    return "\n".join(
        [
            "payflux-pair-v1",
            str(pairing_id),
            challenge,
            str(installation_id),
            str(device_uuid),
            fingerprint,
        ]
    ).encode()


def device_message(
    method: str, path: str, device_id: UUID, timestamp: int, nonce: str, body: bytes
) -> bytes:
    body_hash = hashlib.sha256(body).hexdigest()
    return "\n".join(
        ["payflux-device-v1", method, path, str(device_id), str(timestamp), nonce, body_hash]
    ).encode()


async def device_limit(request: Request, db: DB) -> None:
    await limit_requests(request, db, "device", 120)


@router.post(
    "/organizations/{organization_id}/devices/pairings",
    status_code=201,
    dependencies=[Depends(device_limit)],
)
async def create_pairing(
    organization_id: UUID, data: PairingInput, user: Actor, db: DB
) -> dict[str, object]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "devices.manage")
    receiver = await db.scalar(
        select(ReceiverAccount).where(
            ReceiverAccount.id == data.receiver_id,
            ReceiverAccount.organization_id == organization_id,
        )
    )
    if receiver is None or receiver.status == "DISABLED":
        raise HTTPException(404, "RECEIVER_NOT_FOUND")
    token = secrets.token_urlsafe(32)
    pairing = DevicePairing(
        organization_id=organization_id,
        receiver_id=receiver.id,
        token_hash=digest(token),
        challenge=secrets.token_urlsafe(32),
        expires_at=now() + timedelta(minutes=5),
    )
    db.add(pairing)
    await db.flush()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="device.pairing_created",
            resource_id=pairing.id,
        )
    )
    await db.commit()
    return {
        "pairing_id": pairing.id,
        "token": token,
        "challenge": pairing.challenge,
        "expires_at": pairing.expires_at,
        "api_url": settings.public_api_url,
        "protocol": "payflux-pair-v1",
    }


@router.post(
    "/devices/pair",
    response_model=PairedDeviceOutput,
    status_code=201,
    dependencies=[Depends(device_limit)],
)
async def pair_device(data: PairInput, db: DB) -> dict[str, object]:
    pairing = await db.scalar(
        select(DevicePairing)
        .where(DevicePairing.id == data.pairing_id, DevicePairing.token_hash == digest(data.token))
        .with_for_update()
    )
    if pairing is None or pairing.used_at is not None or pairing.expires_at <= now():
        raise HTTPException(401, "PAIRING_INVALID")
    receiver = await db.scalar(
        select(ReceiverAccount)
        .where(
            ReceiverAccount.id == pairing.receiver_id,
            ReceiverAccount.organization_id == pairing.organization_id,
        )
        .with_for_update()
    )
    if receiver is None or receiver.status == "DISABLED":
        raise HTTPException(409, "RECEIVER_UNAVAILABLE")
    key = public_key(data.public_key)
    canonical_key = key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    fingerprint = hashlib.sha256(canonical_key).hexdigest()
    verify(
        key,
        data.signature,
        pairing_message(
            pairing.id, pairing.challenge, data.installation_id, data.device_uuid, fingerprint
        ),
    )
    device = Device(
        organization_id=pairing.organization_id,
        installation_id=data.installation_id,
        device_uuid=data.device_uuid,
        public_key=base64.b64encode(canonical_key).decode(),
        key_fingerprint=fingerprint,
        label=data.label,
        model=data.model,
        app_version=data.app_version,
    )
    db.add(device)
    try:
        await db.flush()
        db.add(
            DeviceReceiver(
                organization_id=pairing.organization_id,
                device_id=device.id,
                receiver_id=pairing.receiver_id,
            )
        )
        pairing.used_at = now()
        db.add(
            AuditLog(
                organization_id=pairing.organization_id,
                action="device.paired",
                resource_id=device.id,
            )
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "DEVICE_ALREADY_PAIRED") from exc
    return {
        **DeviceOutput.model_validate(device).model_dump(),
        "receiver_id": receiver.id,
        "provider": receiver.provider,
        "environment": receiver.environment,
    }


async def authenticate_device(
    request: Request,
    db: DB,
    x_device_id: Annotated[UUID, Header()],
    x_device_timestamp: Annotated[int, Header()],
    x_device_nonce: Annotated[
        str, Header(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    ],
    x_device_signature: Annotated[str, Header(min_length=64, max_length=256)],
) -> Device:
    if abs(int(now().timestamp()) - x_device_timestamp) > settings.device_timestamp_window:
        raise HTTPException(401, "DEVICE_CLOCK_SKEW")
    device = await db.scalar(select(Device).where(Device.id == x_device_id).with_for_update())
    if device is None:
        raise HTTPException(401, "DEVICE_SIGNATURE_INVALID")
    if device.status == "REVOKED":
        raise HTTPException(401, "DEVICE_REVOKED")
    verify(
        public_key(device.public_key),
        x_device_signature,
        device_message(
            request.method,
            request.url.path,
            device.id,
            x_device_timestamp,
            x_device_nonce,
            await request.body(),
        ),
    )
    await db.execute(
        delete(DeviceNonce).where(
            DeviceNonce.device_id == device.id,
            DeviceNonce.created_at
            < now() - timedelta(seconds=settings.device_timestamp_window * 2),
        )
    )
    db.add(DeviceNonce(device_id=device.id, nonce=x_device_nonce))
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "REPLAY_DETECTED") from exc
    device.clock_drift_seconds = int(now().timestamp()) - x_device_timestamp
    return device


@router.post("/devices/heartbeat", dependencies=[Depends(device_limit)])
async def heartbeat(
    data: Heartbeat, device: Annotated[Device, Depends(authenticate_device)], db: DB
) -> dict[str, object]:
    recovered = data.background_ready and device.offline_notified_at is not None
    device.last_seen_at = now()
    device.queue_depth = data.queue_depth
    device.background_ready = data.background_ready
    device.parser_version = data.parser_version
    device.app_version = data.app_version
    db.add(
        DeviceHeartbeat(
            organization_id=device.organization_id,
            device_id=device.id,
            background_ready=data.background_ready,
        )
    )
    if recovered:
        device.offline_notified_at = None
        applications = await db.scalars(
            select(Application.id).where(Application.organization_id == device.organization_id)
        )
        for application_id in applications:
            event_id = uuid4()
            db.add(
                OutboxEvent(
                    id=event_id,
                    organization_id=device.organization_id,
                    application_id=application_id,
                    event_type="device.recovered",
                    aggregate_type="device",
                    aggregate_id=device.id,
                    payload={"event_id": str(event_id), "device_id": str(device.id)},
                )
            )
    if data.background_ready:
        receivers = await db.scalars(
            select(ReceiverAccount)
            .join(
                DeviceReceiver,
                (DeviceReceiver.receiver_id == ReceiverAccount.id)
                & (DeviceReceiver.organization_id == ReceiverAccount.organization_id),
            )
            .where(
                DeviceReceiver.device_id == device.id,
                DeviceReceiver.organization_id == device.organization_id,
                ReceiverAccount.status == "PENDING_DEVICE",
            )
            .with_for_update(of=ReceiverAccount)
        )
        for receiver in receivers:
            receiver.status = "ACTIVE"
    await db.commit()
    return {
        "status": "accepted",
        "server_time": now(),
        "clock_drift_seconds": device.clock_drift_seconds,
        "next_heartbeat_seconds": 30,
    }


@router.get("/devices/time")
async def device_time() -> dict[str, object]:
    return {"server_time": now(), "unix_seconds": int(now().timestamp())}


@router.get("/organizations/{organization_id}/devices", response_model=list[DeviceOutput])
async def list_devices(organization_id: UUID, user: Actor, db: DB) -> list[Device]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "devices.manage")
    return list(
        await db.scalars(
            select(Device)
            .where(Device.organization_id == organization_id)
            .order_by(Device.created_at.desc())
            .limit(100)
        )
    )


@router.post("/organizations/{organization_id}/devices/{device_id}/revoke", status_code=204)
async def revoke_device(organization_id: UUID, device_id: UUID, user: Actor, db: DB) -> None:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "devices.manage")
    device = await db.scalar(
        select(Device)
        .where(Device.organization_id == organization_id, Device.id == device_id)
        .with_for_update()
    )
    if device is None:
        raise HTTPException(404, "DEVICE_NOT_FOUND")
    if device.status != "REVOKED":
        device.status = "REVOKED"
        device.revoked_at = now()
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_id=user.id,
                action="device.revoked",
                resource_id=device.id,
            )
        )
    await db.commit()
