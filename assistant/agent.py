from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from config import llm
from middlewire import SummarizeAndTrimMiddleware
from state import RentalPropertyState
from tools import tools
from usercontext import UserContext

checkpointer = InMemorySaver()
store = InMemoryStore()

agent = create_agent(
    model=llm,
    tools=tools,
    state_schema=RentalPropertyState,
    middleware=[SummarizeAndTrimMiddleware(max_tokens=500)],
    checkpointer=checkpointer,
    store=store,
    context_schema=UserContext,
)
