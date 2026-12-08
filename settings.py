"""Application settings.

Reads configuration from the environment (plus an optional .env file next to
this module) and validates it once, at import time. Import this before anything
that connects to the database or the model provider.
"""

from __future__ import annotations

import logging
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

PROJECT_ROOT = Path(__file__).resolve().parent
ENV_FILE = PROJECT_ROOT / ".env"

# Fallbacks for local development only. Production requires real secrets.
DEV_SECRET_KEY = "dev-only-access-secret-change-me"
DEV_REFRESH_SECRET_KEY = "dev-only-refresh-secret-change-me"

Environment = Literal["development", "production", "test"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: Environment = "development"
    debug: bool = False
    log_level: str = "INFO"
    # None means "on in development, off in production".
    enable_docs: bool | None = None

    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = ""

    database_url: str | None = None
    # Optional password override for URLs where the password breaks parsing.
    database_password: str | None = None
    database_sslmode: str | None = None
    database_pool_size: int = 5
    database_max_overflow: int = 10
    database_pool_timeout: float = 30.0
    database_pool_recycle: int = 1800
    database_connect_timeout: int = 10
    # Creates missing tables at startup. Never drops or alters anything.
    run_schema_init: bool = True

    langgraph_pool_min_size: int = 1
    langgraph_pool_max_size: int = 10
    langgraph_pool_timeout: float = 30.0

    secret_key: str | None = None
    refresh_secret_key: str | None = None
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    model: str = "openai/gpt-oss-20b"
    model_provider: str = "openai"
    base_url: str | None = None
    api_key: str | None = None
    model_temperature: float = 0.2
    model_timeout_seconds: float = 10.0

    google_api_key: SecretStr | None = None
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = Field(default=768, ge=1)
    vector_collection: str = "rental_listings"
    embedding_chunk_size: int = 500
    embedding_chunk_overlap: int = 50

    seed_data_dir: str = "app_data"

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        if not self.database_url:
            raise ValueError(
                "DATABASE_URL is required, for example "
                "postgresql+psycopg://user:password@host:5432/dbname?sslmode=require"
            )

        # Parse now so a bad URL fails at startup rather than on the first query.
        _ = self._parsed_database_url()

        if self.app_env == "production":
            missing = [
                name
                for name, value in (
                    ("SECRET_KEY", self.secret_key),
                    ("REFRESH_SECRET_KEY", self.refresh_secret_key),
                )
                if not value
            ]
            if missing:
                raise ValueError(
                    "Missing required production secrets: " + ", ".join(missing)
                )
            for name, value in (
                ("SECRET_KEY", self.secret_key),
                ("REFRESH_SECRET_KEY", self.refresh_secret_key),
            ):
                if value is not None and len(value) < 32:
                    raise ValueError(f"{name} must be at least 32 characters in production.")
        else:
            if not self.secret_key:
                self.secret_key = DEV_SECRET_KEY
                logging.getLogger(__name__).warning(
                    "SECRET_KEY is not set, using the development default."
                )
            if not self.refresh_secret_key:
                self.refresh_secret_key = DEV_REFRESH_SECRET_KEY
                logging.getLogger(__name__).warning(
                    "REFRESH_SECRET_KEY is not set, using the development default."
                )

        if self.refresh_secret_key and self.refresh_secret_key == self.secret_key:
            raise ValueError("REFRESH_SECRET_KEY must differ from SECRET_KEY.")

        if self.enable_docs is None:
            self.enable_docs = self.app_env != "production"
        return self

    def _parsed_database_url(self) -> URL:
        """Normalize DATABASE_URL to a URL object using the psycopg 3 driver.

        URLs are parsed rather than string-replaced so passwords containing
        characters like @, /, : or # are decoded and re-encoded correctly.
        """
        raw = (self.database_url or "").strip()
        if raw.startswith("postgres://"):
            raw = "postgresql://" + raw[len("postgres://") :]

        url = make_url(raw)
        if url.drivername in ("postgres", "postgresql"):
            drivername = "postgresql+psycopg"
        elif url.drivername == "postgresql+psycopg":
            drivername = url.drivername
        else:
            raise ValueError(
                "DATABASE_URL must use the psycopg 3 driver "
                f"(postgresql:// or postgresql+psycopg://), got '{url.drivername}'."
            )

        query = dict(url.query)
        if self.database_sslmode and "sslmode" not in query:
            query["sslmode"] = self.database_sslmode

        password = self.database_password if self.database_password is not None else url.password
        return URL.create(
            drivername=drivername,
            username=url.username,
            password=password,
            host=url.host,
            port=url.port,
            database=url.database,
            query=query,
        )

    @property
    def sqlalchemy_database_url(self) -> str:
        return self._parsed_database_url().render_as_string(hide_password=False)

    @property
    def psycopg_conninfo(self) -> str:
        url = self._parsed_database_url().set(drivername="postgresql")
        return url.render_as_string(hide_password=False)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def seed_path(self) -> Path:
        path = Path(self.seed_data_dir)
        return path if path.is_absolute() else PROJECT_ROOT / path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def setup_logging(level: str | None = None) -> None:
    logging.basicConfig(
        level=getattr(logging, (level or settings.log_level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        stream=sys.stdout,
        force=True,
    )


settings = get_settings()
