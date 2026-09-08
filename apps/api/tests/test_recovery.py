import json
from datetime import timedelta

import pytest
from httpx import AsyncClient
from payflux import email_worker
from payflux.models import EmailJob, User, UserAction, now
from payflux.privacy import decrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import PASSWORD, auth, register


async def code(db: AsyncSession, purpose: str) -> tuple[str, UserAction, EmailJob]:
    row = (
        await db.execute(
            select(UserAction, EmailJob)
            .join(EmailJob)
            .where(UserAction.purpose == purpose)
            .order_by(UserAction.created_at.desc())
        )
    ).first()
    assert row
    action, job = row
    content = json.loads(decrypt(job.payload_encrypted))
    token = content["body"].split("\n\n")[1]
    assert token not in job.payload_encrypted and token != action.token_hash
    return token, action, job


async def test_recovery_single_use_privacy_and_revocation(
    client: AsyncClient, db: AsyncSession
) -> None:
    pair, email, _ = await register(client)
    missing = await client.post("/api/v1/auth/reset/request", json={"email": "absent@example.com"})
    found = await client.post("/api/v1/auth/reset/request", json={"email": email})
    assert found.status_code == missing.status_code == 202
    assert found.json() == missing.json()
    token, action, _ = await code(db, "reset")
    assert token not in found.text
    assert (
        await client.post("/api/v1/auth/verify/confirm", json={"token": token})
    ).status_code == 400
    assert (
        await client.post("/api/v1/auth/reset/confirm", json={"token": token, "password": "short"})
    ).status_code == 422
    password = " new password with whitespace "
    assert (
        await client.post("/api/v1/auth/reset/confirm", json={"token": token, "password": password})
    ).status_code == 204
    assert (
        await client.post("/api/v1/auth/reset/confirm", json={"token": token, "password": password})
    ).status_code == 400
    assert (await client.get("/api/v1/auth/me", headers=auth(pair))).status_code == 401
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": pair["refresh_token"]})
    ).status_code == 401
    assert (
        await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    ).status_code == 401
    assert (
        await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    ).status_code == 200
    assert action.used_at


async def test_verification_expiry_and_email_retry(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    pair, email, _ = await register(client)
    await client.post("/api/v1/auth/verify/request", json={"email": email})
    token, action, job = await code(db, "verify")
    sent = []

    def unavailable(payload: str) -> None:
        raise OSError("private upstream information")

    monkeypatch.setattr(email_worker, "deliver", unavailable)
    assert await email_worker.process_one(db)
    assert job.attempts == 1 and job.finished_at is None and job.payload_encrypted
    monkeypatch.setattr(email_worker, "deliver", sent.append)
    job.available_at = now() - timedelta(seconds=1)
    await db.flush()
    assert await email_worker.process_one(db)
    assert len(sent) == 1 and token in sent[0]
    assert job.finished_at and job.payload_encrypted is None
    assert (
        await client.post("/api/v1/auth/verify/confirm", json={"token": token})
    ).status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=auth(pair))).json()["email_verified"]
    assert (
        await client.post("/api/v1/auth/verify/confirm", json={"token": token})
    ).status_code == 400
    await client.post("/api/v1/auth/reset/request", json={"email": email})
    reset_token, reset_action, reset_job = await code(db, "reset")
    reset_action.expires_at = now() - timedelta(seconds=1)
    await db.flush()
    assert (
        await client.post(
            "/api/v1/auth/reset/confirm", json={"token": reset_token, "password": PASSWORD}
        )
    ).status_code == 400
    assert await email_worker.process_one(db)
    assert reset_job.payload_encrypted is None and len(sent) == 1
    user = await db.scalar(select(User).where(User.email == email))
    assert user and user.email_verified_at


def test_smtp_delivery_to_local_sink(monkeypatch: pytest.MonkeyPatch) -> None:
    import socketserver
    import threading

    from payflux.config import settings

    received: list[bytes] = []

    class Sink(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            self.wfile.write(b"220 localhost test sink\r\n")
            while line := self.rfile.readline():
                command = line.split()[0].upper()
                if command == b"DATA":
                    self.wfile.write(b"354 send message\r\n")
                    body = b""
                    while (part := self.rfile.readline()) != b".\r\n":
                        if not part:
                            return
                        body += part
                    received.append(body)
                    self.wfile.write(b"250 accepted\r\n")
                elif command == b"QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    return
                else:
                    self.wfile.write(b"250 OK\r\n")

    with socketserver.TCPServer(("127.0.0.1", 0), Sink) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
        monkeypatch.setattr(settings, "smtp_port", server.server_address[1])
        monkeypatch.setattr(settings, "smtp_starttls", False)
        try:
            email_worker.deliver(
                json.dumps(
                    {"to": "fixture@example.com", "subject": "Test code", "body": "synthetic-code"}
                )
            )
        finally:
            server.shutdown()
            thread.join(timeout=2)
    assert len(received) == 1 and b"synthetic-code" in received[0]
    monkeypatch.setattr(settings, "smtp_host", "mail.example.com")
    with pytest.raises(RuntimeError, match="SMTP_TLS_REQUIRED"):
        email_worker.deliver("{}")
