from langchain.tools import ToolException, ToolRuntime, tool

from assistant.state import RentalPropertyState
from assistant.usercontext import UserContext

PREFERENCES_KEY = "preferences"


def _namespace(user_id: str) -> tuple[str, str]:
    return ("users", user_id)


def _require_store(runtime: ToolRuntime[UserContext, RentalPropertyState]):
    if runtime.store is None:
        raise ToolException("Long-term memory store is not configured.")
    return runtime.store


@tool
async def save_preferred_city(
    city: str, runtime: ToolRuntime[UserContext, RentalPropertyState]
) -> str:
    """Save the user's preferred city to long-term memory so it is remembered across future conversations."""
    if runtime.context is None:
        raise ToolException("No user context available, cannot save preferences.")

    store = _require_store(runtime)
    await store.aput(
        namespace=_namespace(runtime.context.user_id),
        key=PREFERENCES_KEY,
        value={"preferred_city": city},
    )
    return f"Saved '{city}' as your preferred city for future conversations."


@tool
async def get_preferred_city(runtime: ToolRuntime[UserContext, RentalPropertyState]) -> str:
    """Retrieve the user's saved preferred city from long-term memory."""
    if runtime.context is None:
        raise ToolException("No user context available, cannot read preferences.")

    store = _require_store(runtime)
    item = await store.aget(
        namespace=_namespace(runtime.context.user_id), key=PREFERENCES_KEY
    )
    if item and item.value.get("preferred_city"):
        return f"User's preferred city is {item.value['preferred_city']}."
    return "No preferred city saved yet."
