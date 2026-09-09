from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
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
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserAction(Identity, Base):
    __tablename__ = "user_actions"
    __table_args__ = (CheckConstraint("purpose IN ('reset','verify')"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(10))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailJob(Identity, Base):
    __tablename__ = "email_jobs"
    action_id: Mapped[UUID] = mapped_column(ForeignKey("user_actions.id"), unique=True)
    payload_encrypted: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
        ForeignKeyConstraint(
            ["organization_id", "receiver_id"],
            ["receiver_accounts.organization_id", "receiver_accounts.id"],
            name="orders_organization_id_receiver_id_fkey",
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
    receiver_id: Mapped[UUID | None] = mapped_column(index=True)
    sender_encrypted: Mapped[str | None] = mapped_column(String(255))
    sender_hash: Mapped[str | None] = mapped_column(String(64))


class Device(Identity, Base):
    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("status IN ('ACTIVE','REVOKED')"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    installation_id: Mapped[UUID] = mapped_column(unique=True)
    device_uuid: Mapped[UUID] = mapped_column(unique=True)
    public_key: Mapped[str] = mapped_column(String(512))
    key_fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(120))
    platform: Mapped[str] = mapped_column(String(20), default="ANDROID")
    model: Mapped[str] = mapped_column(String(120))
    app_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clock_drift_seconds: Mapped[int | None]
    queue_depth: Mapped[int] = mapped_column(default=0)
    background_ready: Mapped[bool] = mapped_column(default=False)
    parser_version: Mapped[str | None] = mapped_column(String(40))
    offline_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceHeartbeat(Identity, Base):
    __tablename__ = "device_heartbeats"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "device_id"], ["devices.organization_id", "devices.id"]
        ),
        Index("ix_device_heartbeats_organization_created_at", "organization_id", "created_at"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    device_id: Mapped[UUID] = mapped_column(index=True)
    background_ready: Mapped[bool]


class DeviceReceiver(Base):
    __tablename__ = "device_receivers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "device_id"], ["devices.organization_id", "devices.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "receiver_id"],
            ["receiver_accounts.organization_id", "receiver_accounts.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(primary_key=True)
    device_id: Mapped[UUID] = mapped_column(primary_key=True)
    receiver_id: Mapped[UUID] = mapped_column(primary_key=True)


class DevicePairing(Identity, Base):
    __tablename__ = "device_pairings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "receiver_id"],
            ["receiver_accounts.organization_id", "receiver_accounts.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    receiver_id: Mapped[UUID]
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    challenge: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceNonce(Base):
    __tablename__ = "device_nonces"
    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class CheckoutSession(Identity, Base):
    __tablename__ = "checkout_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "order_id"], ["orders.organization_id", "orders.id"]
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    order_id: Mapped[UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IncomingTransaction(Identity, Base):
    __tablename__ = "incoming_transactions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "receiver_id"],
            ["receiver_accounts.organization_id", "receiver_accounts.id"],
        ),
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "environment", "provider", "provider_transaction_id"),
        UniqueConstraint("organization_id", "receiver_id", "source_hash"),
        CheckConstraint("amount_minor > 0 AND amount_minor <= 1000000000000"),
        CheckConstraint("currency = 'BDT'"),
        CheckConstraint("environment IN ('test','live')"),
        CheckConstraint("source IN ('DEVICE_EVENT','SIMULATOR')"),
        CheckConstraint("status IN ('AVAILABLE','RESERVED','CONSUMED','REVIEW','REJECTED')"),
        CheckConstraint("confidence BETWEEN 0 AND 100"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    receiver_id: Mapped[UUID] = mapped_column(index=True)
    environment: Mapped[str] = mapped_column(String(4))
    provider: Mapped[str] = mapped_column(String(10))
    sender_encrypted: Mapped[str] = mapped_column(String(255))
    sender_hash: Mapped[str] = mapped_column(String(64))
    sender_last4: Mapped[str] = mapped_column(String(4))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="BDT")
    provider_transaction_id: Mapped[str | None] = mapped_column(String(64))
    payment_reference: Mapped[str | None] = mapped_column(String(64), index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source: Mapped[str] = mapped_column(String(20))
    source_hash: Mapped[str] = mapped_column(String(64))
    parser_version: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[int]
    status: Mapped[str] = mapped_column(String(12), default="AVAILABLE")
    reason_codes: Mapped[list[str]] = mapped_column(JSONB, default=list)


class TransactionObservation(Identity, Base):
    __tablename__ = "transaction_observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "device_id"], ["devices.organization_id", "devices.id"]
        ),
        UniqueConstraint("device_id", "event_id"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    transaction_id: Mapped[UUID] = mapped_column(index=True)
    device_id: Mapped[UUID]
    event_id: Mapped[UUID]
    request_hash: Mapped[str] = mapped_column(String(64))
    normalized_encrypted: Mapped[str | None]
    outcome: Mapped[str] = mapped_column(String(24))


class RiskEvent(Identity, Base):
    __tablename__ = "risk_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    transaction_id: Mapped[UUID] = mapped_column(index=True)
    code: Mapped[str] = mapped_column(String(40))


class ApiKey(Identity, Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(16), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list[str]] = mapped_column(JSONB)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_ip: Mapped[str | None] = mapped_column(String(64))


class ApiRequestLog(Identity, Base):
    __tablename__ = "api_request_logs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    api_key_id: Mapped[UUID] = mapped_column(ForeignKey("api_keys.id"), index=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(512))
    ip_address: Mapped[str | None] = mapped_column(String(64))


class TransactionReservation(Identity, Base):
    __tablename__ = "transaction_reservations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
        CheckConstraint("status IN ('ACTIVE','CONFIRMED','EXPIRED','CANCELLED')"),
        Index(
            "uq_active_transaction_reservation",
            "transaction_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    transaction_id: Mapped[UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_id: Mapped[str] = mapped_column(String(64))


class Payment(Identity, Base):
    __tablename__ = "payments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "order_id"], ["orders.organization_id", "orders.id"]
        ),
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("transaction_id"),
        Index(
            "uq_confirmed_payment_order",
            "order_id",
            unique=True,
            postgresql_where=text("order_id IS NOT NULL AND status = 'CONFIRMED'"),
        ),
        CheckConstraint("status IN ('CONFIRMED','REVERSED')"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    transaction_id: Mapped[UUID]
    order_id: Mapped[UUID | None]
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="BDT")
    provider: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12), default="CONFIRMED")
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PaymentMatch(Identity, Base):
    __tablename__ = "payment_matches"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "payment_id"], ["payments.organization_id", "payments.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "order_id"], ["orders.organization_id", "orders.id"]
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    payment_id: Mapped[UUID] = mapped_column(unique=True)
    transaction_id: Mapped[UUID] = mapped_column(unique=True)
    order_id: Mapped[UUID | None]
    method: Mapped[str] = mapped_column(String(20))
    reason_codes: Mapped[list[str]] = mapped_column(JSONB)


class LedgerEntry(Identity, Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "payment_id"], ["payments.organization_id", "payments.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "order_id"], ["orders.organization_id", "orders.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    payment_id: Mapped[UUID | None] = mapped_column(index=True)
    order_id: Mapped[UUID | None] = mapped_column(index=True)
    transaction_id: Mapped[UUID | None] = mapped_column(index=True)
    entry_type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class OutboxEvent(Identity, Base):
    __tablename__ = "outbox_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "application_id", "target_endpoint_id"],
            [
                "webhook_endpoints.organization_id",
                "webhook_endpoints.application_id",
                "webhook_endpoints.id",
            ],
        ),
        CheckConstraint("status IN ('PENDING','PROCESSING','PROCESSED','DEAD')"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    aggregate_type: Mapped[str] = mapped_column(String(40))
    aggregate_id: Mapped[UUID]
    payload: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    lock_token: Mapped[UUID | None]
    target_endpoint_id: Mapped[UUID | None]


class WebhookEndpoint(Identity, Base):
    __tablename__ = "webhook_endpoints"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "application_id", "id"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    url: Mapped[str] = mapped_column(String(2048))
    subscribed_events: Mapped[list[str]] = mapped_column(JSONB)
    secret_encrypted: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(default=True)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebhookDelivery(Identity, Base):
    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        UniqueConstraint("endpoint_id", "outbox_event_id", "attempt_number"),
        CheckConstraint("status IN ('SUCCEEDED','FAILED')"),
    )
    endpoint_id: Mapped[UUID] = mapped_column(ForeignKey("webhook_endpoints.id"), index=True)
    outbox_event_id: Mapped[UUID] = mapped_column(ForeignKey("outbox_events.id"), index=True)
    delivery_id: Mapped[UUID] = mapped_column(unique=True)
    attempt_number: Mapped[int]
    status: Mapped[str] = mapped_column(String(12))
    response_status: Mapped[int | None]
    error_code: Mapped[str | None] = mapped_column(String(40))
    duration_ms: Mapped[int]
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UsageEvent(Identity, Base):
    __tablename__ = "usage_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID] = mapped_column(index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[int] = mapped_column(default=1)
    resource_id: Mapped[UUID | None]


class ReconciliationCase(Identity, Base):
    __tablename__ = "reconciliation_cases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["incoming_transactions.organization_id", "incoming_transactions.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "order_id"], ["orders.organization_id", "orders.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "payment_id"], ["payments.organization_id", "payments.id"]
        ),
        CheckConstraint("decision IN ('AUTO_MATCH','MANUAL_REVIEW','NO_MATCH','REJECTED')"),
        CheckConstraint("status IN ('OPEN','RESOLVED')"),
        CheckConstraint("score BETWEEN 0 AND 100"),
        UniqueConstraint("transaction_id"),
    )
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    application_id: Mapped[UUID | None] = mapped_column(index=True)
    transaction_id: Mapped[UUID] = mapped_column(index=True)
    order_id: Mapped[UUID | None] = mapped_column(index=True)
    payment_id: Mapped[UUID | None] = mapped_column(index=True)
    decision: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="OPEN", index=True)
    score: Mapped[int]
    reason_codes: Mapped[list[str]] = mapped_column(JSONB)
    conflicts: Mapped[list[str]] = mapped_column(JSONB)
    candidate_order_ids: Mapped[list[str]] = mapped_column(JSONB)
    resolved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    resolution_note: Mapped[str | None] = mapped_column(String(500))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
