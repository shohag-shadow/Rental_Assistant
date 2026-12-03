from contextlib import asynccontextmanager
from fastapi import FastAPI

from database.db import engine, langgraph_pool, checkpointer, store
from api.models.base import Base
# Ensure all models are imported before create_all runs
from api import models  # noqa: F401
from api.router import auth, users,chat
from dotenv import load_dotenv
load_dotenv()

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await langgraph_pool.open()
    await checkpointer.setup()
    await store.setup()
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
