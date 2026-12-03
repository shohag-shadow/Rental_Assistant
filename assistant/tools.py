"""Rental property tools backed by the PostgreSQL ``rental_property`` table."""

from typing import Any

from langchain.messages import ToolMessage
from langchain.tools import ToolException, ToolRuntime, tool
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import select

from assistant.store_tools import get_search_preferences, save_search_preferences
from api.models.property.model import Property
from database.db import AsyncSessionLocal


def _summary(prop: Property) -> str:
    """One-line property description used inside tool messages."""
    return (
        f"{prop.property_id} | {prop.name} | {prop.city}, {prop.country} | "
        f"{prop.number_of_bedrooms} bed / {prop.number_of_bathrooms} bath | "
        f"{prop.rent} {prop.currency}/month"
    )


def _details(prop: Property) -> dict[str, Any]:
    """Full property payload returned to the model."""
    return {
        "property_id": prop.property_id,
        "name": prop.name,
        "city": prop.city,
        "country": prop.country,
        "rent": prop.rent,
        "currency": prop.currency,
        "number_of_bedrooms": prop.number_of_bedrooms,
        "number_of_bathrooms": prop.number_of_bathrooms,
        "amenities": list(prop.amenity or []),
        "policy": dict(prop.policy or {}),
        "latitude": float(prop.lat),
        "longitude": float(prop.lon),
        "description": prop.description,
    }


class PropertySearchInput(BaseModel):
    city: str = Field(
        min_length=2,
        max_length=50,
        description="City to search for a rental property (e.g., 'Dhaka', 'Chattogram', 'Delhi').",
    )
    bedrooms: int = Field(
        ge=1,
        le=20,
        description="Minimum number of bedrooms required.",
    )
    price: int = Field(
        ge=1,
        le=10_000_000,
        description="Maximum monthly rent budget the user can pay, in the local currency.",
    )
    currency: str | None = Field(
        default=None,
        max_length=10,
        description="Optional ISO-like currency filter such as 'BDT', 'INR' or 'LKR'. Leave empty to search every currency.",
    )
    country: str | None = Field(
        default=None,
        max_length=50,
        description="Optional country filter such as 'Bangladesh' or 'India'.",
    )


class GetPropertyDetails(BaseModel):
    property_id: str = Field(
        min_length=1,
        max_length=50,
        description="The unique property ID, e.g. 'BD-DHK-0268'.",
    )


@tool(args_schema=PropertySearchInput)
async def search_properties(
    city: str,
    bedrooms: int,
    price: int,
    runtime: ToolRuntime,
    currency: str | None = None,
    country: str | None = None,
) -> Command:
    """Search rental properties in the database by city, minimum bedrooms, and maximum monthly rent."""
    statement = (
        select(Property)
        .where(
            Property.city.ilike(f"%{city.strip()}%"),
            Property.number_of_bedrooms >= bedrooms,
            Property.rent <= price,
        )
        .order_by(Property.rent.asc())
        .limit(10)
    )
    if currency:
        statement = statement.where(Property.currency.ilike(currency.strip()))
    if country:
        statement = statement.where(Property.country.ilike(f"%{country.strip()}%"))

    async with AsyncSessionLocal() as session:
        result = await session.execute(statement)
        matches = list(result.scalars().all())

        available_cities: list[str] = []
        if not matches:
            cities_result = await session.execute(
                select(Property.city).distinct().order_by(Property.city)
            )
            available_cities = list(cities_result.scalars().all())

    matched_ids = [prop.property_id for prop in matches]
    if matches:
        content = f"Found {len(matched_ids)} matching properties:\n" + "\n".join(
            _summary(prop) for prop in matches
        )
    else:
        content = (
            "No properties matched the search. "
            f"Cities with available listings: {', '.join(available_cities) or 'none'}."
        )

    return Command(
        update={
            "matched_property": matched_ids,
            "search_criteria": {
                "city": city,
                "bedrooms": bedrooms,
                "price": price,
                "currency": currency,
                "country": country,
            },
            "search_complete": True,
            "messages": [
                ToolMessage(
                    content=content,
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )


search_properties.handle_tool_error = True


@tool(args_schema=GetPropertyDetails)
async def get_property_details(property_id: str) -> dict[str, Any]:
    """Retrieve full details (rent, bedrooms, bathrooms, amenities, policies) for a specific property using its ID."""
    async with AsyncSessionLocal() as session:
        prop = await session.get(Property, property_id.strip())

    if prop is None:
        raise ToolException(f"Property with ID {property_id} does not exist.")
    return _details(prop)


get_property_details.handle_tool_error = True


@tool
async def get_minimum_priced_property(
    runtime: ToolRuntime,
) -> dict[str, Any]:
    """Find and return the cheapest property from the user's previously matched search results."""
    matched_ids: list[str] = runtime.state.get("matched_property", [])
    if not matched_ids:
        raise ToolException(
            "No matched properties found in state. Run `search_properties` first."
        )

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Property)
            .where(Property.property_id.in_(matched_ids))
            .order_by(Property.rent.asc())
            .limit(1)
        )
        cheapest = result.scalars().first()

    if cheapest is None:
        raise ToolException(
            "The previously matched properties are no longer in the database. Run `search_properties` again."
        )
    return _details(cheapest)


get_minimum_priced_property.handle_tool_error = True


tools = [
    search_properties,
    get_property_details,
    get_minimum_priced_property,
    get_search_preferences,
    save_search_preferences,
]
