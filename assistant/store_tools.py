from typing import Any
from langchain.tools import ToolRuntime, tool
from langgraph.types import Command
from langchain.messages import ToolMessage
from assistant.state import RentalPropertyState
from assistant.usercontext import UserContext

@tool
def save_preferred_city(city: str, runtime: ToolRuntime[UserContext, RentalPropertyState]) -> str:
    """Save the user's preferred city to long-term memory so it is remembered across future conversations."""
    user_id = runtime.context.user_id
    runtime.store.put(
        namespace=("users", user_id),
        key="preferences",
        value={"preferred_city": city},
    )
    return f"Saved '{city}' as your preferred city for future conversations."


@tool
def get_preferred_city(runtime: ToolRuntime[UserContext, RentalPropertyState]) -> str:
    """Retrieve the user's saved preferred city from long-term memory."""
    user_id = runtime.context.user_id
    item = runtime.store.get(namespace=("users", user_id), key="preferences")
    if item and item.value.get("preferred_city"):
        return f"User's preferred city is {item.value['preferred_city']}."
    return "No preferred city saved yet."
