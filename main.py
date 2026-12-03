from contextlib import asynccontextmanager

from fastapi import FastAPI

from database.db import engine
from  api.models.base import Base

from api.router import auth, users


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title="Rental-property-assistant", lifespan=lifespan)

app.include_router(auth.router)
app.include_router(users.router)


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok"}
