from functools import lru_cache

from langchain.agents import create_agent

from assistant.config import llm
from database.db import get_checkpointer, get_store
from assistant.middlewire import (
    SummarizeAndTrimMiddleware,
    ToolCallValidationMiddleware,
)
from assistant.state import RentalPropertyState
from assistant.tools import tools
from assistant.usercontext import UserContext


@lru_cache(maxsize=1)
def get_agent():
    """Compile the agent once, inside the app's event loop."""
    return create_agent(
        model=llm,
        tools=tools,
        state_schema=RentalPropertyState,
        middleware=[
            SummarizeAndTrimMiddleware(max_tokens=1000),
            ToolCallValidationMiddleware(),
        ],
        checkpointer=get_checkpointer(),
        store=get_store(),
        context_schema=UserContext,
    )
