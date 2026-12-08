"""Database engine, sessions and the LangGraph persistence singletons.

Connection details come from settings, which provides both the SQLAlchemy URL
and the psycopg conninfo for the same PostgreSQL database.
"""

import logging
from collections.abc import AsyncGenerator

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres.aio import AsyncPostgresStore
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from settings import settings

logger = logging.getLogger(__name__)

engine = create_async_engine(
    settings.sqlalchemy_database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=settings.database_pool_size,
    max_overflow=settings.database_max_overflow,
    pool_timeout=settings.database_pool_timeout,
    pool_recycle=settings.database_pool_recycle,
    connect_args={"connect_timeout": settings.database_connect_timeout},
)

AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Request-scoped session dependency."""
    async with AsyncSessionLocal() as session:
        yield session


async def verify_connection() -> None:
    """Raise a readable error when the database cannot be reached."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - re-raised with context
        raise RuntimeError(
            "Cannot connect to the PostgreSQL database. Check DATABASE_URL "
            "(host, port, user, password, database name and sslmode) and that the "
            "server accepts connections from this host.\n"
            f"Original error: {type(exc).__name__}: {exc}"
        ) from exc


# Shared pool for the checkpointer and the store. Opened by the app lifespan or
# by database.init_db, never on import, because AsyncPostgresSaver captures the
# running loop in its constructor.
langgraph_pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
    conninfo=settings.psycopg_conninfo,
    min_size=settings.langgraph_pool_min_size,
    max_size=settings.langgraph_pool_max_size,
    timeout=settings.langgraph_pool_timeout,
    connection_class=AsyncConnection[DictRow],
    kwargs={"autocommit": True, "row_factory": dict_row},
    check=AsyncConnectionPool.check_connection,
    open=False,
)

_checkpointer: AsyncPostgresSaver | None = None
_store: AsyncPostgresStore | None = None


def get_checkpointer() -> AsyncPostgresSaver:
    """Build the checkpointer lazily, from async code."""
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = AsyncPostgresSaver(langgraph_pool)
    return _checkpointer


def get_store() -> AsyncPostgresStore:
    """Build the long-term store lazily, from async code."""
    global _store
    if _store is None:
        _store = AsyncPostgresStore(langgraph_pool)
    return _store


def reset_langgraph_clients() -> None:
    global _checkpointer, _store
    _checkpointer = None
    _store = None
