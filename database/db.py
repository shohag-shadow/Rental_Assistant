from collections.abc import AsyncGenerator
from psycopg_pool import AsyncConnectionPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres.aio import AsyncPostgresStore
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row



DATABASE_URL = "postgresql+psycopg://app:app@localhost:5432/rental_property"
LANGGRAPH_DB_URL = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session

langgraph_pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
    conninfo=LANGGRAPH_DB_URL,
    max_size=20,
    connection_class=AsyncConnection[DictRow],
    kwargs={"autocommit": True, "row_factory": dict_row},
    open=False,
)

_checkpointer: AsyncPostgresSaver | None = None
_store: AsyncPostgresStore | None = None


def get_checkpointer() -> AsyncPostgresSaver:
    """Build the async checkpointer inside the running event loop.

    ``AsyncPostgresSaver.__init__`` captures ``asyncio.get_running_loop()``, but
    uvicorn imports the app before starting its loop, so this cannot happen at
    module import time. Call this from async code (lifespan, endpoints).
    """
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = AsyncPostgresSaver(langgraph_pool)
    return _checkpointer


def get_store() -> AsyncPostgresStore:
    """Build the long-term memory store lazily, from async code."""
    global _store
    if _store is None:
        _store = AsyncPostgresStore(langgraph_pool)
    return _store