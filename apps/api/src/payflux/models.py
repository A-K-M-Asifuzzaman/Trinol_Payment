from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from payflux.db import Base


def now() -> datetime:
    return datetime.now(UTC)


class Identity:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class User(Identity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class Organization(Identity, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(120))


class Member(Base):
    __tablename__ = "organization_members"
    __table_args__ = (
        CheckConstraint("role IN ('owner','admin','developer','finance','support','viewer')"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))


class Application(Identity, Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("environment IN ('test','live')"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    environment: Mapped[str] = mapped_column(String(4), default="test")


class UserSession(Identity, Base):
    __tablename__ = "user_sessions"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    family_id: Mapped[UUID] = mapped_column(index=True, default=uuid4)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invitation(Identity, Base):
    __tablename__ = "organization_invitations"
    __table_args__ = (
        CheckConstraint("role IN ('admin','developer','finance','support','viewer')"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Identity, Base):
    __tablename__ = "audit_logs"
    organization_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[UUID | None]


class RateLimit(Base):
    __tablename__ = "rate_limits"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    bucket: Mapped[int] = mapped_column(primary_key=True)
    attempts: Mapped[int]


class ReceiverAccount(Identity, Base):
    __tablename__ = "receiver_accounts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "environment", "provider", "phone_hash"),
        CheckConstraint("environment IN ('test','live')"),
        CheckConstraint("provider IN ('BKASH','NAGAD','ROCKET','UPAY')"),
        CheckConstraint("account_type = 'PERSONAL'"),
        CheckConstraint("confirmation_method = 'DEVICE_EVENT'"),
        CheckConstraint("status IN ('PENDING_DEVICE','ACTIVE','DISABLED')"),
        CheckConstraint("soft_daily_limit_minor IS NULL OR soft_daily_limit_minor > 0"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    provider: Mapped[str] = mapped_column(String(10))
    environment: Mapped[str] = mapped_column(String(4))
    label: Mapped[str] = mapped_column(String(120))
    phone_encrypted: Mapped[str] = mapped_column(String(255))
    phone_hash: Mapped[str] = mapped_column(String(64))
    last4: Mapped[str] = mapped_column(String(4))
    account_type: Mapped[str] = mapped_column(String(12), default="PERSONAL")
    confirmation_method: Mapped[str] = mapped_column(String(16), default="DEVICE_EVENT")
    status: Mapped[str] = mapped_column(String(16), default="PENDING_DEVICE")
    priority: Mapped[int] = mapped_column(default=0)
    soft_daily_limit_minor: Mapped[int | None] = mapped_column(BigInteger)


class Order(Identity, Base):
    __tablename__ = "orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("application_id", "idempotency_key"),
        CheckConstraint("amount_minor > 0 AND amount_minor <= 1000000000000"),
        CheckConstraint("currency = 'BDT'"),
        CheckConstraint(
            "preferred_provider IS NULL OR preferred_provider IN ('BKASH','NAGAD','ROCKET','UPAY')"
        ),
        CheckConstraint(
            "status IN ('CREATED','AWAITING_PAYMENT','CANDIDATE_FOUND','VERIFYING','CONFIRMED',"
            "'MANUAL_REVIEW','EXPIRED','CANCELLED','FAILED')"
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    public_id: Mapped[UUID] = mapped_column(unique=True, default=uuid4)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    reference: Mapped[str | None] = mapped_column(String(128))
    payment_reference: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(String(500))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="BDT")
    preferred_provider: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(24), default="CREATED")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    safe_metadata: Mapped[dict[str, JsonValue]] = mapped_column(JSONB, default=dict)
