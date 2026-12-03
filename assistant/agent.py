from langchain.agents import create_agent

from assistant.config import llm
from database.db import checkpointer, store
from assistant.middlewire import SummarizeAndTrimMiddleware
from assistant.state import RentalPropertyState
from assistant.tools import tools
from assistant.usercontext import UserContext

agent = create_agent(
    model=llm,
    tools=tools,
    state_schema=RentalPropertyState,
    middleware=[SummarizeAndTrimMiddleware(max_tokens=500)],
    checkpointer=checkpointer,
    store=store,
    context_schema=UserContext,
)
