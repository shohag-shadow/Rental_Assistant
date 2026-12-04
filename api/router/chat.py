from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from langchain_core.runnables import RunnableConfig
from assistant.agent import get_agent
from api.auth.security import get_current_user
from api.models.chat.model import Chat
from api.models.chat.schema import (
    ChatCreate,
    ChatHistoryResponse,
    ChatResponse,
    ChatTurnResponse,
    ChatUpdate,
    MessageCreate,
    MessageItem,
)
from api.models.user.model import User
from database.db import get_checkpointer, get_db
from assistant.usercontext import UserContext

router = APIRouter(prefix="/chats", tags=["Chats"])


# --- Helper: Verify Thread Ownership ---
async def _get_user_chat(thread_id: str, user_id: int, db: AsyncSession) -> Chat:
    result = await db.execute(
        select(Chat).where(Chat.thread_id == thread_id, Chat.user_id == user_id)
    )
    chat = result.scalar_one_or_none()
    if not chat:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat thread not found",
        )
    return chat


# --- 1. Create a New Chat Thread ---
@router.post("/", response_model=ChatResponse, status_code=status.HTTP_201_CREATED)
async def create_chat(
    payload: ChatCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    new_chat = Chat(
        user_id=current_user.id,
        title=payload.title or "New Chat",
    )
    db.add(new_chat)
    await db.commit()
    await db.refresh(new_chat)
    return new_chat


# --- 2. List All Chats for Current User ---
@router.get("/", response_model=list[ChatResponse])
async def list_chats(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(
        select(Chat)
        .where(Chat.user_id == current_user.id)
        .order_by(Chat.created_at.desc())
    )
    return result.scalars().all()


async def _load_thread_messages(agent: Any, config: RunnableConfig) -> list[AnyMessage]:
    """Rebuild the whole conversation from the thread's checkpoint history.

    ``SummarizeAndTrimMiddleware`` replaces ``state["messages"]`` every turn with
    the running summary plus the trimmed tail, so the newest checkpoint no longer
    holds older turns. Those turns are still stored in earlier checkpoints, so
    walk them oldest to newest and keep the first occurrence of each message.
    """
    collected: list[AnyMessage] = []
    seen: set[str] = set()

    snapshots = [snapshot async for snapshot in agent.aget_state_history(config)]
    for snapshot in reversed(snapshots):
        values = snapshot.values or {}
        for message in values.get("messages", []):
            # System prompts are rebuilt on every turn; the old copies are noise.
            if isinstance(message, SystemMessage):
                continue
            key = message.id or f"{message.type}:{message.content}"
            if key in seen:
                continue
            seen.add(key)
            collected.append(message)

    return collected


# --- 3. Load Full Message History from LangGraph Checkpointer ---
@router.get("/{thread_id}", response_model=ChatHistoryResponse)
async def get_chat_history(
    thread_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    chat = await _get_user_chat(thread_id, current_user.id, db)

    config: RunnableConfig = {
        "configurable": {
            "thread_id": chat.thread_id,
            "user_id": str(current_user.id),
        }
    }
    agent = get_agent()
    state_snapshot = await agent.aget_state(config)

    raw_messages = await _load_thread_messages(agent, config)
    formatted_messages: list[MessageItem] = []

    for msg in raw_messages:
        if isinstance(msg, HumanMessage):
            role = "user"
        elif isinstance(msg, AIMessage):
            role = "assistant"
        elif isinstance(msg, SystemMessage):
            role = "system"
        elif isinstance(msg, ToolMessage):
            role = "tool"
        else:
            continue

        if msg.content:
            formatted_messages.append(MessageItem(role=role, content=str(msg.content)))

    return ChatHistoryResponse(
        thread_id=chat.thread_id,
        title=chat.title,
        messages=formatted_messages,
        context_full=bool(state_snapshot.values.get("context_full", False))
        if state_snapshot.values
        else False,
    )


# --- 4. Send a Message & Invoke Agent ---
@router.post("/{thread_id}/messages", response_model=ChatTurnResponse)
async def send_message(
    thread_id: str,
    payload: MessageCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    chat = await _get_user_chat(thread_id, current_user.id, db)

    config: RunnableConfig = {
        "configurable": {
            "thread_id": chat.thread_id,
            "user_id": str(current_user.id),
        }
    }

    result = await get_agent().ainvoke(
        {"messages": [HumanMessage(content=payload.content)]},
        config=config,
        context=UserContext(user_id=str(current_user.id)),
    )

    reply_text = str(result["messages"][-1].content)
    return ChatTurnResponse(
        thread_id=chat.thread_id,
        reply=reply_text,
        context_full=bool(result.get("context_full", False)),
    )


# --- 5. Rename a Chat Thread ---
@router.patch("/{thread_id}", response_model=ChatResponse)
async def rename_chat(
    thread_id: str,
    payload: ChatUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    chat = await _get_user_chat(thread_id, current_user.id, db)
    chat.title = payload.title
    await db.commit()
    await db.refresh(chat)
    return chat


# --- 6. Delete a Chat Thread & Its Checkpoints ---
@router.delete("/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(
    thread_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    chat = await _get_user_chat(thread_id, current_user.id, db)

    await get_checkpointer().adelete_thread(chat.thread_id)

    await db.delete(chat)
    await db.commit()
