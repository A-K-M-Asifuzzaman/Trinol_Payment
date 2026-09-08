"""Create test-only checkout links and keep signed simulator heartbeats alive locally."""

import argparse
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from payflux.devices import device_message, pairing_message


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--web", default="http://localhost:3000")
    parser.add_argument("--minutes", type=int, default=30)
    args = parser.parse_args()
    if urlparse(args.api).hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("The demonstration only runs against a local API")
    if not 1 <= args.minutes <= 60:
        parser.error("Choose 1–60 minutes")
    with httpx.Client(base_url=args.api, timeout=10) as client:

        def post(path: str, data: dict, headers: dict | None = None) -> dict:
            response = client.post(path, json=data, headers=headers)
            response.raise_for_status()
            return response.json()

        tokens = post(
            "/api/v1/auth/register",
            {
                "email": f"demo-{uuid4()}@example.com",
                "password": secrets.token_urlsafe(32),
                "organization_name": "Trinol local demo",
            },
        )
        auth = {"Authorization": f"Bearer {tokens['access_token']}"}
        org = client.get("/api/v1/auth/me", headers=auth).json()["organizations"][0]["id"]
        app = post(
            f"/api/v1/organizations/{org}/applications",
            {"name": "Trinol Demo Store", "environment": "test"},
            auth,
        )
        devices = []
        for provider in ["BKASH", "NAGAD", "ROCKET", "UPAY"]:
            receiver = post(
                f"/api/v1/organizations/{org}/receivers",
                {
                    "label": f"Simulated {provider}",
                    "provider": provider,
                    "phone": "01712345678",
                    "environment": "test",
                },
                auth,
            )
            pairing = post(
                f"/api/v1/organizations/{org}/devices/pairings",
                {"receiver_id": receiver["id"]},
                auth,
            )
            key = ec.generate_private_key(ec.SECP256R1())
            public = key.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            installation, device_uuid = uuid4(), uuid4()
            message = pairing_message(
                UUID(pairing["pairing_id"]),
                pairing["challenge"],
                installation,
                device_uuid,
                hashlib.sha256(public).hexdigest(),
            )
            device = post(
                "/api/v1/devices/pair",
                {
                    "pairing_id": pairing["pairing_id"],
                    "token": pairing["token"],
                    "installation_id": str(installation),
                    "device_uuid": str(device_uuid),
                    "public_key": base64.b64encode(public).decode(),
                    "signature": base64.b64encode(
                        key.sign(message, ec.ECDSA(hashes.SHA256()))
                    ).decode(),
                    "label": f"{provider} test simulator",
                    "model": "Development simulator",
                    "app_version": "demo-1",
                },
            )
            devices.append((UUID(device["id"]), key))
        links = []
        for reference in ["DEMO-500", "DEMO-SECOND"]:
            order = post(
                f"/api/v1/organizations/{org}/applications/{app['id']}/orders",
                {"amount_minor": 50000, "reference": reference},
                {**auth, "Idempotency-Key": str(uuid4())},
            )
            links.append(f"{args.web}/pay/{order['public_id']}")
        deadline = time.monotonic() + args.minutes * 60
        printed = False
        while time.monotonic() < deadline:
            for device_id, key in devices:
                body = json.dumps(
                    {
                        "queue_depth": 0,
                        "background_ready": True,
                        "parser_version": "demo-1",
                        "app_version": "demo-1",
                    }
                ).encode()
                stamp, nonce = int(time.time()), uuid4().hex
                message = device_message(
                    "POST", "/api/v1/devices/heartbeat", device_id, stamp, nonce, body
                )
                response = client.post(
                    "/api/v1/devices/heartbeat",
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-Device-ID": str(device_id),
                        "X-Device-Timestamp": str(stamp),
                        "X-Device-Nonce": nonce,
                        "X-Device-Signature": base64.b64encode(
                            key.sign(message, ec.ECDSA(hashes.SHA256()))
                        ).decode(),
                    },
                )
                response.raise_for_status()
            if not printed:
                print(
                    "Test checkouts (no real payment; heartbeats only):",
                    *links,
                    sep="\n",
                    flush=True,
                )
                printed = True
            time.sleep(30)


if __name__ == "__main__":
    main()
