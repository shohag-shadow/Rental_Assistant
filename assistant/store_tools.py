"""Cross-conversation search preferences, stored in the LangGraph Postgres store."""

from typing import Any

from langchain.tools import ToolException, ToolRuntime, tool
from pydantic import BaseModel, Field

from assistant.state import RentalPropertyState
from assistant.usercontext import UserContext

PREFERENCES_KEY = "preferences"

# Canonical criteria fields, matching the keys `search_properties` writes to state.
CRITERIA_FIELDS = ("city", "bedrooms", "price", "currency", "country")


def _namespace(user_id: str) -> tuple[str, str]:
    return ("users", user_id)


def _require_store(runtime: ToolRuntime[UserContext, RentalPropertyState]):
    if runtime.store is None:
        raise ToolException("Long-term memory store is not configured.")
    return runtime.store


def _require_user_id(runtime: ToolRuntime[UserContext, RentalPropertyState]) -> str:
    if runtime.context is None:
        raise ToolException(
            "No user context available, cannot read or save search preferences."
        )
    return runtime.context.user_id


def _clean(values: dict[str, Any]) -> dict[str, Any]:
    """Keep only non-empty criteria, so blanks never erase a saved value."""
    cleaned: dict[str, Any] = {}
    for field in CRITERIA_FIELDS:
        value = values.get(field)
        if isinstance(value, str):
            value = value.strip()
        if value not in (None, ""):
            cleaned[field] = value
    return cleaned


async def load_preferences(store: Any, user_id: str) -> dict[str, Any]:
    """Read the saved search criteria, accepting the older city-only shape."""
    if store is None:
        return {}
    item = await store.aget(_namespace(user_id), PREFERENCES_KEY)
    stored = dict(item.value) if item and item.value else {}
    if not stored.get("city") and stored.get("preferred_city"):
        stored["city"] = stored["preferred_city"]
    return _clean(stored)


async def merge_preferences(
    store: Any, user_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    """Merge new criteria into the saved ones and persist the combined set."""
    merged = await load_preferences(store, user_id)
    merged.update(_clean(updates))
    await store.aput(
        namespace=_namespace(user_id),
        key=PREFERENCES_KEY,
        value=merged,
    )
    return merged


def describe_preferences(preferences: dict[str, Any]) -> str:
    """Turn saved criteria into a short readable sentence fragment."""
    parts: list[str] = []
    if preferences.get("city"):
        parts.append(f"city {preferences['city']}")
    if preferences.get("country"):
        parts.append(f"country {preferences['country']}")
    if preferences.get("bedrooms"):
        parts.append(f"at least {preferences['bedrooms']} bedrooms")
    if preferences.get("price"):
        amount = str(preferences["price"])
        if preferences.get("currency"):
            amount = f"{amount} {preferences['currency']}"
        parts.append(f"max rent {amount}")
    elif preferences.get("currency"):
        parts.append(f"currency {preferences['currency']}")
    return ", ".join(parts)


class SaveSearchPreferencesInput(BaseModel):
    city: str | None = Field(
        default=None,
        min_length=2,
        max_length=50,
        description="Preferred city, e.g. 'Dhaka'. Leave empty to keep the saved city.",
    )
    bedrooms: int | None = Field(
        default=None,
        ge=1,
        le=20,
        description="Minimum number of bedrooms the user wants.",
    )
    price: int | None = Field(
        default=None,
        ge=1,
        le=10_000_000,
        description="Maximum monthly rent the user can pay, in the local currency.",
    )
    currency: str | None = Field(
        default=None,
        max_length=10,
        description="Currency of the budget, e.g. 'BDT', 'INR', 'LKR'.",
    )
    country: str | None = Field(
        default=None,
        max_length=50,
        description="Preferred country, e.g. 'Bangladesh'.",
    )


@tool(args_schema=SaveSearchPreferencesInput)
async def save_search_preferences(
    runtime: ToolRuntime[UserContext, RentalPropertyState],
    city: str | None = None,
    bedrooms: int | None = None,
    price: int | None = None,
    currency: str | None = None,
    country: str | None = None,
) -> str:
    """Save the user's rental search criteria (city, bedrooms, max rent, currency, country) to long-term memory so they are reused in later conversations. Only call this when the user asks you to remember something. Pass every criterion you know; omitted fields keep their previously saved value. Call it with no arguments right after a search to save that search's criteria."""
    store = _require_store(runtime)
    user_id = _require_user_id(runtime)

    updates = _clean(
        {
            "city": city,
            "bedrooms": bedrooms,
            "price": price,
            "currency": currency,
            "country": country,
        }
    )
    if not updates:
        updates = _clean(dict(runtime.state.get("search_criteria") or {}))
    if not updates:
        raise ToolException(
            "No search criteria given and no earlier search in this conversation to save."
        )

    merged = await merge_preferences(store, user_id, updates)
    return f"Saved search preferences: {describe_preferences(merged)}."


save_search_preferences.handle_tool_error = True


@tool
async def get_search_preferences(
    runtime: ToolRuntime[UserContext, RentalPropertyState],
) -> str:
    """Retrieve every search criterion (city, bedrooms, max rent, currency, country) previously saved to long-term memory."""
    preferences = await load_preferences(_require_store(runtime), _require_user_id(runtime))
    if not preferences:
        return "No search preferences saved yet."
    return f"Saved search preferences: {describe_preferences(preferences)}."


get_search_preferences.handle_tool_error = True
