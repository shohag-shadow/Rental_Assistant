"""FastAPI application entry point.

Settings are validated at import time. The lifespan checks the database,
creates missing tables if enabled, opens the LangGraph pool, prepares its
tables, and compiles the agent. Shutdown closes the pools and engine.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

# Imported first so a bad environment stops the process before anything else.
from settings import settings, setup_logging

from database.db import (
    engine,
    get_checkpointer,
    get_store,
    langgraph_pool,
    reset_langgraph_clients,
    verify_connection,
)
from database.embedding import get_embeddings
from database.init_db import create_application_tables
from api import models  # noqa: F401  (registers every SQLAlchemy model on Base.metadata)
from api.router import auth, users, chat
from assistant.agent import get_agent

setup_logging()
logger = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"


async def _startup() -> None:
    await verify_connection()
    logger.info("Database connection verified.")

    if settings.run_schema_init:
        await create_application_tables()

    await langgraph_pool.open(wait=True, timeout=settings.langgraph_pool_timeout)
    try:
        await get_checkpointer().setup()
        await get_store().setup()
        logger.info("LangGraph checkpoint and store tables ready.")
        await asyncio.to_thread(get_embeddings)
        logger.info("Gemini embedding client ready.")
        get_agent()  # compiled once the pool is open
    except Exception:
        await langgraph_pool.close()
        raise


async def _shutdown() -> None:
    get_agent.cache_clear()
    reset_langgraph_clients()
    if not langgraph_pool.closed:
        await langgraph_pool.close()
    await engine.dispose()
    logger.info("Database pools closed.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Rent Assist (env=%s, docs=%s).", settings.app_env, settings.enable_docs)
    try:
        await _startup()
    except Exception:
        logger.exception(
            "Application startup failed. Fix the reported problem and restart; "
            "see README.md (Troubleshooting) for common deployment issues."
        )
        raise
    try:
        yield
    finally:
        await _shutdown()


app = FastAPI(
    title="Rental-property-assistant",
    version="1.0.0",
    debug=settings.debug,
    docs_url="/docs" if settings.enable_docs else None,
    redoc_url="/redoc" if settings.enable_docs else None,
    openapi_url="/openapi.json" if settings.enable_docs else None,
    lifespan=lifespan,
)

# The bundled frontend is same-origin, so CORS is only added when configured.
if settings.cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    logger.info("CORS enabled for: %s", ", ".join(settings.cors_origin_list))


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log the failure and return a generic message."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(chat.router)


@app.get("/health", tags=["Health"])
async def health_check():
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
async def readiness_check():
    """Readiness probe, includes a database query."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        logger.warning("Readiness check failed: database is unreachable.", exc_info=True)
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": "unreachable"},
        )
    return {"status": "ready", "database": "ok"}


# Single-page frontend for the endpoints above (mounted last so the API wins).
app.mount(
    "/",
    StaticFiles(directory=FRONTEND_DIR, html=True),
    name="frontend",
)
