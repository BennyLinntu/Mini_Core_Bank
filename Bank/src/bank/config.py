"""Settings from environment variables. The app refuses to start with weak secrets."""

import base64
import binascii
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BANK_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    timezone: str = "Pacific/Auckland"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # The app connects as a login in the bank_app group. Migrations use the owner.
    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    pool_size: int = Field(default=10, ge=1, le=100)

    jwt_secret: SecretStr
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    max_failed_logins: int = Field(default=5, ge=3, le=20)
    lockout_minutes: int = Field(default=15, ge=1, le=1440)
    login_rate_per_minute: int = Field(default=10, ge=1)
    request_rate_per_minute: int = Field(default=300, ge=1)

    # Metrics use their own port, so the public address never shows them. 0 turns them off.
    metrics_host: str = "127.0.0.1"
    metrics_port: int = Field(default=0, ge=0, le=65535)

    # 32 random bytes in base64, for AES-256-GCM.
    field_encryption_key: SecretStr

    @field_validator("jwt_secret")
    @classmethod
    def _long_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("BANK_JWT_SECRET must have at least 32 characters")
        return value

    @field_validator("field_encryption_key")
    @classmethod
    def _valid_key(cls, value: SecretStr) -> SecretStr:
        try:
            raw = base64.b64decode(value.get_secret_value(), validate=True)
        except binascii.Error:
            raise ValueError("BANK_FIELD_ENCRYPTION_KEY must be base64") from None
        if len(raw) != 32:
            raise ValueError("BANK_FIELD_ENCRYPTION_KEY must be 32 bytes")
        return value

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def encryption_key_bytes(self) -> bytes:
        return base64.b64decode(self.field_encryption_key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
