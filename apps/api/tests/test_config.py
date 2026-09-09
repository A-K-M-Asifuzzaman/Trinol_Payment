import pytest
from cryptography.fernet import Fernet
from payflux.config import Settings
from pydantic import SecretStr, ValidationError


def test_production_configuration_fails_closed() -> None:
    assert Settings(database_url="postgres://db.example/payflux").database_url == (
        "postgresql+asyncpg://db.example/payflux"
    )
    with pytest.raises(ValidationError):
        Settings(environment="production")
    with pytest.raises(ValidationError, match="valid Fernet key"):
        Settings(
            environment="production",
            jwt_secret=SecretStr("x" * 32),
            data_encryption_key=SecretStr("invalid"),
        )
    configured = Settings(
        environment="production",
        jwt_secret=SecretStr("x" * 32),
        data_encryption_key=SecretStr(Fernet.generate_key().decode()),
        database_url="postgresql+asyncpg://app:secret@db.example.com/payflux",
        public_api_url="https://api.example.com",
        public_web_url="https://pay.example.com",
        cors_origins=["https://merchant.example.com"],
        smtp_host="smtp.example.com",
        smtp_starttls=True,
    )
    assert configured.environment == "production"
