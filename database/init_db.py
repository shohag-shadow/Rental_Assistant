"""Database setup.

    python -m database.init_db
    python -m database.init_db --check

Enables the vector extension, creates any missing application tables, creates
the LangGraph checkpoint/store tables, and creates the pgvector tables and
collection. Every step is additive and safe to run more than once.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from sqlalchemy import text

from settings import settings, setup_logging

logger = logging.getLogger(__name__)


async def _wait_for_connection(seconds: float) -> None:
    from database.db import verify_connection

    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(0.0, seconds)
    delay = 1.0
    while True:
        try:
            await verify_connection()
            return
        except RuntimeError as exc:
            if loop.time() >= deadline:
                raise
            logger.warning("Database not ready (%s). Retrying in %.0fs...", exc, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 10.0)


async def enable_vector_extension() -> None:
    from database.db import engine

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    logger.info("pgvector extension is enabled.")


async def create_application_tables() -> None:
    from api.models.base import Base
    from database.db import engine

    import api.models  # noqa: F401 - registers the models on Base.metadata

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Application tables are up to date.")


async def setup_langgraph_persistence() -> None:
    """Create checkpoint and store tables. The pool must already be open."""
    from database.db import get_checkpointer, get_store

    await get_checkpointer().setup()
    await get_store().setup()
    logger.info("LangGraph checkpoint and store tables are up to date.")


async def setup_vector_store() -> None:
    from database.embedding import ensure_vector_store_ready

    await ensure_vector_store_ready()
    logger.info("Vector tables and collection '%s' are ready.", settings.vector_collection)


async def check_status() -> dict[str, object]:
    """Report what exists. Read-only."""
    from database.db import engine

    async with engine.connect() as conn:
        extension = await conn.scalar(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        )
        tables = await conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' ORDER BY tablename"
            )
        )
        table_names = [row[0] for row in tables]

        counts: dict[str, int] = {}
        for table in ("users", "chats", "rental_property", "langchain_pg_embedding"):
            if table in table_names:
                counts[table] = await conn.scalar(text(f'SELECT count(*) FROM "{table}"')) or 0

    return {"extension": bool(extension), "tables": table_names, "counts": counts}


async def initialize(wait_seconds: float = 0.0) -> None:
    from database.db import engine, langgraph_pool

    await _wait_for_connection(wait_seconds)
    await enable_vector_extension()
    await create_application_tables()

    await langgraph_pool.open(wait=True, timeout=settings.langgraph_pool_timeout)
    try:
        await setup_langgraph_persistence()
    finally:
        await langgraph_pool.close()

    await setup_vector_store()
    await engine.dispose()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Initialize the Rent Assist database.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Only report existing tables, counts and the vector extension.",
    )
    parser.add_argument(
        "--wait-seconds",
        type=float,
        default=0.0,
        help="Retry the connection for this many seconds before failing.",
    )
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> int:
    from database.db import engine

    if args.check:
        try:
            status = await check_status()
        finally:
            await engine.dispose()
        print(f"pgvector extension: {'yes' if status['extension'] else 'NO'}")
        print(f"tables ({len(status['tables'])}): {', '.join(status['tables']) or 'none'}")
        for table, count in status["counts"].items():
            print(f"  {table}: {count} rows")
        return 0

    await initialize(wait_seconds=args.wait_seconds)
    status = await check_status()
    logger.info(
        "Initialization complete: %d tables, %d properties, %d vector rows.",
        len(status["tables"]),
        status["counts"].get("rental_property", 0),
        status["counts"].get("langchain_pg_embedding", 0),
    )
    await engine.dispose()
    return 0


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    args = _parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
