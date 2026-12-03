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

checkpointer = AsyncPostgresSaver(langgraph_pool)
store = AsyncPostgresStore(langgraph_pool)