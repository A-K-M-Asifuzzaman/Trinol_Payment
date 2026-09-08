import hashlib
import hmac
import json

from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import JsonValue

from payflux.config import settings


def cipher() -> Fernet:
    key = settings.data_encryption_key
    if key is None:
        raise HTTPException(503, "ENCRYPTION_NOT_CONFIGURED")
    try:
        return Fernet(key.get_secret_value().encode())
    except ValueError as exc:
        raise HTTPException(503, "ENCRYPTION_NOT_CONFIGURED") from exc


def encrypt(value: str) -> str:
    return cipher().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return cipher().decrypt(value.encode()).decode()


def phone_fingerprint(value: str) -> str:
    cipher()  # Validate configuration before accessing the key.
    assert settings.data_encryption_key is not None
    return hmac.new(
        settings.data_encryption_key.get_secret_value().encode(),
        b"phone-lookup:" + value.encode(),
        hashlib.sha256,
    ).hexdigest()


def validate_metadata(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    def depth(item: JsonValue, level: int) -> None:
        if level > 4:
            raise ValueError("Metadata nesting exceeds four levels")
        if isinstance(item, dict):
            for child in item.values():
                depth(child, level + 1)
        elif isinstance(item, list):
            for child in item:
                depth(child, level + 1)

    depth(value, 0)
    if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) > 4096:
        raise ValueError("Metadata exceeds 4096 UTF-8 bytes")
    return value
