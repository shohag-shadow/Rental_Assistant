from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from database.db import engine, get_checkpointer, get_store, langgraph_pool
from api.models.base import Base
# Ensure all models are imported before create_all runs
from api import models  # noqa: F401
from api.router import auth, users, chat
from assistant.agent import get_agent
from dotenv import load_dotenv
load_dotenv()

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await langgraph_pool.open()
    await get_checkpointer().setup()
    await get_store().setup()
    get_agent()  # compile once, now that the pool is open
    yield
    await langgraph_pool.close()
    await engine.dispose()


app = FastAPI(title="Rental-property-assistant", lifespan=lifespan)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(chat.router)

@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok"}

# Single-page frontend for the endpoints above (mounted last so the API wins).
app.mount(
    "/",
    StaticFiles(directory=Path(__file__).parent / "frontend", html=True),
    name="frontend",
)
