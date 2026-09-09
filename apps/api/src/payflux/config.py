from typing import Literal, Self

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAYFLUX_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://payflux:payflux@localhost:5432/payflux"
    cors_origins: list[str] = ["http://localhost:3000"]
    environment: Literal["development", "test", "production"] = "development"
    jwt_secret: SecretStr | None = None
    data_encryption_key: SecretStr | None = None
    access_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    refresh_ttl_seconds: int = Field(default=2592000, ge=3600, le=7776000)
    auth_attempts_per_minute: int = Field(default=20, ge=1, le=1000)
    api_attempts_per_minute: int = Field(default=600, ge=10, le=10000)
    operator_attempts_per_minute: int = Field(default=120, ge=10, le=1000)
    device_timestamp_window: int = Field(default=300, ge=30, le=600)
    device_online_seconds: int = Field(default=120, ge=30, le=600)
    reservation_ttl_seconds: int = Field(default=60, ge=30, le=300)
    sensitive_retention_days: int = Field(default=30, ge=1, le=365)
    public_api_url: str = "http://localhost:8000"
    public_web_url: str = "http://localhost:3000"
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str = "noreply@example.com"
    smtp_starttls: bool = True

    @field_validator("database_url", mode="before")
    @classmethod
    def async_database_url(cls, value: object) -> object:
        if isinstance(value, str) and value.startswith(("postgres://", "postgresql://")):
            return "postgresql+asyncpg://" + value.split("://", 1)[1]
        return value

    @model_validator(mode="after")
    def secure_production(self) -> Self:
        if self.environment != "production":
            return self
        jwt = self.jwt_secret.get_secret_value() if self.jwt_secret else ""
        if len(jwt) < 32 or self.data_encryption_key is None:
            raise ValueError("Production authentication and encryption keys are required")
        try:
            Fernet(self.data_encryption_key.get_secret_value().encode())
        except (TypeError, ValueError) as exc:
            raise ValueError("Production encryption key must be a valid Fernet key") from exc
        if "payflux:payflux@localhost" in self.database_url:
            raise ValueError("Production database credentials must be configured")
        if not self.public_api_url.startswith("https://") or not self.public_web_url.startswith(
            "https://"
        ):
            raise ValueError("Production public URLs must use HTTPS")
        if not self.cors_origins or any(
            not origin.startswith("https://") for origin in self.cors_origins
        ):
            raise ValueError("Production CORS origins must use HTTPS")
        if not self.smtp_host or not self.smtp_starttls:
            raise ValueError("Production SMTP with STARTTLS is required")
        return self


settings = Settings()
