from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAYFLUX_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://payflux:payflux@localhost:5432/payflux"
    cors_origins: list[str] = ["http://localhost:3000"]
    environment: str = "development"
    jwt_secret: SecretStr | None = None
    data_encryption_key: SecretStr | None = None
    access_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    refresh_ttl_seconds: int = Field(default=2592000, ge=3600, le=7776000)
    auth_attempts_per_minute: int = Field(default=20, ge=1, le=1000)


settings = Settings()
