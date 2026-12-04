from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


# --- Thread / Chat Session Schemas ---

class ChatCreate(BaseModel):
    title: str | None = Field(default="New Chat", max_length=255)


class ChatUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)


class ChatResponse(BaseModel):
    id: int
    user_id: int
    thread_id: str
    title: str
    created_at: datetime

    # Allows FastAPI to serialize SQLAlchemy ORM objects directly
    model_config = ConfigDict(from_attributes=True)


# --- Message & History Schemas (Bridging LangGraph State) ---

class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, description="User prompt sent to the assistant")


class MessageItem(BaseModel):
    role: Literal["user", "assistant", "system", "tool"]
    content: str


class ChatHistoryResponse(BaseModel):
    thread_id: str
    title: str
    messages: list[MessageItem]
    context_full: bool = False


class ChatTurnResponse(BaseModel):
    thread_id: str
    reply: str
    context_full: bool = False
