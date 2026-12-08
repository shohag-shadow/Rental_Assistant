import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from settings import Settings

BASE = {
    "database_url": "postgresql://app:app@localhost:5432/rental_property",
    "app_env": "test",
}


def make_settings(**overrides) -> Settings:
    values = {**BASE, **overrides}
    return Settings(_env_file=None, **values)


def test_special_characters_in_url_password_survive_round_trip():
    settings = make_settings(
        database_url=(
            "postgresql://app:p%40ss%2Fword%3A1@db.example.com:5432/rental"
            "?sslmode=require"
        )
    )

    sqlalchemy_url = make_url(settings.sqlalchemy_database_url)
    assert sqlalchemy_url.drivername == "postgresql+psycopg"
    # SQLAlchemy decodes percent escapes, so the real password is intact.
    assert sqlalchemy_url.password == "p@ss/word:1"

    # The psycopg conninfo re-encodes the same password and keeps query params.
    assert settings.psycopg_conninfo.startswith("postgresql://app:p%40ss%2Fword%3A1@")
    assert "sslmode=require" in settings.psycopg_conninfo


def test_password_override_is_escaped_for_both_drivers():
    settings = make_settings(database_password="p@ss/w#rd")

    assert make_url(settings.sqlalchemy_database_url).password == "p@ss/w#rd"
    assert "p%40ss%2Fw%23rd" in settings.psycopg_conninfo
    assert settings.psycopg_conninfo.count("@") == 1


def test_heroku_style_scheme_is_normalized():
    settings = make_settings(database_url="postgres://app:app@host:5432/db")
    assert make_url(settings.sqlalchemy_database_url).drivername == "postgresql+psycopg"
    assert settings.psycopg_conninfo.startswith("postgresql://")


def test_non_psycopg_driver_is_rejected():
    with pytest.raises(ValidationError) as exc:
        make_settings(database_url="postgresql+asyncpg://app:app@host:5432/db")
    assert "psycopg 3" in str(exc.value)


def test_database_url_is_required():
    # An explicit None outranks the DATABASE_URL set by conftest.
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, app_env="test", database_url=None)
    assert "DATABASE_URL is required" in str(exc.value)


def test_production_requires_both_secrets():
    with pytest.raises(ValidationError) as exc:
        make_settings(app_env="production", secret_key=None, refresh_secret_key=None)
    message = str(exc.value)
    assert "SECRET_KEY" in message and "REFRESH_SECRET_KEY" in message


def test_production_rejects_short_secrets():
    with pytest.raises(ValidationError) as exc:
        make_settings(app_env="production", secret_key="short", refresh_secret_key="x" * 40)
    assert "at least 32 characters" in str(exc.value)


def test_refresh_key_must_differ_from_access_key():
    with pytest.raises(ValidationError) as exc:
        make_settings(secret_key="a" * 40, refresh_secret_key="a" * 40)
    assert "must differ" in str(exc.value)


def test_docs_default_follows_environment():
    production = make_settings(
        app_env="production",
        secret_key="a" * 40,
        refresh_secret_key="b" * 40,
    )
    assert production.enable_docs is False
    assert make_settings().enable_docs is True


def test_cors_origins_are_split_and_trimmed():
    settings = make_settings(cors_origins="https://a.example, https://b.example ,")
    assert settings.cors_origin_list == ["https://a.example", "https://b.example"]


def test_seed_path_is_absolute():
    assert make_settings().seed_path.is_absolute()
