from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Input):
    email: EmailStr
    # Password whitespace is meaningful; override the global stripping policy.
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()

    @field_validator("password", mode="wrap")
    @classmethod
    def preserve_password(cls, value: str, handler: object) -> str:
        if not isinstance(value, str) or not 12 <= len(value) <= 128:
            raise ValueError("Password must be between 12 and 128 characters")
        return value


class Registration(Credentials):
    organization_name: str = Field(min_length=1, max_length=120)


class Refresh(Input):
    refresh_token: str = Field(min_length=32, max_length=256)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class ApplicationInput(Input):
    name: str = Field(min_length=1, max_length=120)
    environment: Literal["test", "live"] = "test"


class ApplicationOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    environment: str


class InviteInput(Input):
    email: EmailStr
    role: Literal["admin", "developer", "finance", "support", "viewer"]


class InviteAccept(Input):
    token: str = Field(min_length=32, max_length=256)
