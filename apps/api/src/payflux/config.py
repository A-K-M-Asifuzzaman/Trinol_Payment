from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAYFLUX_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://payflux:payflux@localhost:5432/payflux"
    cors_origins: list[str] = ["http://localhost:3000"]
    environment: str = "development"


settings = Settings()
