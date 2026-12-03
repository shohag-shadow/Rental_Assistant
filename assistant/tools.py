from typing import Any, NotRequired
from langchain.agents import AgentState
from langchain.messages import ToolMessage
from langchain.tools import ToolException, ToolRuntime, tool
from langgraph.types import Command
from pydantic import BaseModel, Field
from assistant.store_tools import get_preferred_city,save_preferred_city
PROPERTIES = [
    {"id": 1, "name": "Dhaka house 1", "city": "Dhaka", "bedrooms": 2, "price": 18000},
    {"id": 2, "name": "Dhaka house 2", "city": "Dhaka", "bedrooms": 3, "price": 25000},
    {"id": 3, "name": "Maya house", "city": "Chattogram", "bedrooms": 2, "price": 15000},
    {"id": 4, "name": "Dhaka house 9", "city": "Dhaka", "bedrooms": 2, "price": 20000},
]

class PropertySearchInput(BaseModel):
    city: str = Field(
        min_length=2,
        max_length=100,
        description="City to search for a rental property (e.g., 'Dhaka', 'Chattogram').",
    )
    bedrooms: int = Field(
        ge=1,
        le=20,
        description="Minimum number of bedrooms required.",
    )
    price: int = Field(
        ge=1,
        le=1000000,
        description="Maximum monthly rent budget the user can pay.",
    )

class GetPropertyDetails(BaseModel):
    id: int = Field(ge=1, description="The unique numeric ID of the property.")

@tool(args_schema=PropertySearchInput)
def search_properties(
    city: str,
    bedrooms: int,
    price: int,
    runtime: ToolRuntime,
) -> Command:
    """Search for available rental properties matching a city, minimum bedrooms, and maximum rent budget."""
    matched_ids: list[int] = []
    response: list[str] = []

    for prop in PROPERTIES:
        if (
            prop["city"].lower() == city.lower()
            and prop["bedrooms"] >= bedrooms
            and prop["price"] <= price
        ):
            matched_ids.append(prop["id"])  # Append the int ID, not the dict!
            response.append(prop["name"])

    summary = ", ".join(response) if response else "None"
    return Command(
        update={
            "matched_property": matched_ids,
            "search_criteria": {
                "city": city,
                "bedrooms": bedrooms,
                "price": price,
            },
            "search_complete": True,
            "messages": [
                ToolMessage(
                    content=f"Found {len(matched_ids)} matching properties: {summary}",
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )



search_properties.handle_tool_error = True


@tool(args_schema=GetPropertyDetails)
def get_property_details(id: int) -> dict[str, Any]:
    """Retrieve full details (name, city, bedrooms, and rent price) for a specific property using its ID."""
    for prop in PROPERTIES:
        if prop["id"] == id:
            return prop
    raise ToolException(f"Property with ID {id} does not exist.")

get_property_details.handle_tool_error = True


@tool
def get_minimum_priced_property(
    runtime: ToolRuntime,
) -> dict[str, Any]:
    """Find and return the cheapest property from the user's previously matched search results."""
    matched_ids: list[int] = runtime.state.get("matched_property", [])
    if not matched_ids:
        raise ToolException(
            "No matched properties found in state. Run `search_properties` first."
        )

    matched_props = [p for p in PROPERTIES if p["id"] in matched_ids]
    return min(matched_props, key=lambda p: p["price"])


get_minimum_priced_property.handle_tool_error = True



tools = [search_properties, get_property_details, get_minimum_priced_property,get_preferred_city,save_preferred_city]
