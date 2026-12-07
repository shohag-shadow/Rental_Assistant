"""Rental property tools backed by the PostgreSQL ``rental_property`` table."""

from typing import Any

from langchain.messages import ToolMessage
from langchain.tools import ToolException, ToolRuntime, tool
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import func, select

PAGE_SIZE = 10

from assistant.store_tools import get_search_preferences, save_search_preferences
from api.models.property.model import Property
from database.db import AsyncSessionLocal
from assistant.embedding_tools import semantic_search_properties,search_app_policy_and_license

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
    city: str | None = Field(
        default=None,
        min_length=2,
        max_length=50,
        description="City to search for a rental property (e.g., 'Dhaka', 'Chattogram', 'Delhi'). Only omit when fetching page 2+ of the current search.",
    )
    bedrooms: int | None = Field(
        default=None,
        ge=1,
        le=20,
        description="Minimum number of bedrooms required. Only omit when fetching page 2+ of the current search.",
    )
    price: int | None = Field(
        default=None,
        ge=1,
        le=10_000_000,
        description="Maximum monthly rent budget the user can pay, in the local currency. Only omit when fetching page 2+ of the current search.",
    )
    currency: str | None = Field(
        default=None,
        max_length=10,
        description="Optional ISO-like currency filter such as 'BDT', 'INR' or 'LKR'.",
    )
    country: str | None = Field(
        default=None,
        max_length=50,
        description="Optional country filter such as 'Bangladesh' or 'India'.",
    )
    page: int = Field(
        default=1,
        ge=1,
        le=100,
        description="Results page, starting at 1. Use page=2, 3, ... when the user asks for more options or more results.",
    )


class GetPropertyDetails(BaseModel):
    property_id: str = Field(
        min_length=1,
        max_length=50,
        description="The unique property ID, e.g. 'BD-DHK-0268'.",
    )


@tool(args_schema=PropertySearchInput)
async def search_properties(
    runtime: ToolRuntime,
    city: str | None = None,
    bedrooms: int | None = None,
    price: int | None = None,
    currency: str | None = None,
    country: str | None = None,
    page: int = 1,
) -> Command:
    """Search rental properties by city, minimum bedrooms and maximum monthly rent. Results are paged: ask for page=2, 3, ... to see further matches for the same criteria."""
    previous: dict[str, Any] = (
        dict(runtime.state.get("search_criteria") or {}) if page > 1 else {}
    )
    criteria: dict[str, Any] = {
        "city": city if city is not None else previous.get("city"),
        "bedrooms": bedrooms if bedrooms is not None else previous.get("bedrooms"),
        "price": price if price is not None else previous.get("price"),
        "currency": currency if currency is not None else previous.get("currency"),
        "country": country if country is not None else previous.get("country"),
    }
    missing = [
        name for name in ("city", "bedrooms", "price")
        if criteria[name] in (None, "")
    ]
    if missing:
        raise ToolException(
            f"Missing search criteria: {', '.join(missing)}. Provide city, bedrooms "
            "and price for a new search; page 2+ reuses the current search when "
            "they are omitted."
        )

    filters = [
        Property.city.ilike(f"%{str(criteria['city']).strip()}%"),
        Property.number_of_bedrooms >= int(criteria["bedrooms"]),
        Property.rent <= int(criteria["price"]),
    ]
    if criteria.get("currency"):
        filters.append(Property.currency.ilike(str(criteria["currency"]).strip()))
    if criteria.get("country"):
        filters.append(
            Property.country.ilike(f"%{str(criteria['country']).strip()}%")
        )

    offset = (page - 1) * PAGE_SIZE
    statement = (
        select(Property)
        .where(*filters)
        .order_by(Property.rent.asc(), Property.property_id.asc())
        .offset(offset)
        .limit(PAGE_SIZE)
    )

    async with AsyncSessionLocal() as session:
        total = (
            await session.execute(select(func.count()).select_from(Property).where(*filters))
        ).scalar_one()
        result = await session.execute(statement)
        matches = list(result.scalars().all())

        available_cities: list[str] = []
        if not matches and page == 1:
            cities_result = await session.execute(
                select(Property.city).distinct().order_by(Property.city)
            )
            available_cities = list(cities_result.scalars().all())

    matched_ids = [prop.property_id for prop in matches]
    pages = max(1, -(-total // PAGE_SIZE))

    if matches:
        first = offset + 1
        last = offset + len(matches)
        budget = str(criteria["price"])
        if criteria.get("currency"):
            budget += f" {criteria['currency']}"
        content = (
            f"Page {page} of {pages} | results {first}-{last} of {total} | "
            f"{criteria['city']}, min {criteria['bedrooms']} bedrooms, "
            f"max {budget}/month\n"
            + "\n".join(_summary(prop) for prop in matches)
        )
        if page < pages:
            content += (
                f"\n\n{total - last} more results available. Fetch page {page + 1} "
                "with search_properties to show them."
            )
        else:
            content += "\n\nThis is the last page of results."
    elif total and page > pages:
        content = (
            f"Page {page} is out of range: there are only {pages} page(s) of "
            f"results ({total} matches). Fetch page 1-{pages} instead."
        )
    elif total:
        content = (
            f"No results on page {page} of {pages} ({total} matches). Fetch "
            f"page 1-{pages} instead."
        )
    else:
        content = (
            "No properties matched the search. "
            f"Cities with available listings: {', '.join(available_cities) or 'none'}."
        )

    update: dict[str, Any] = {
        "search_criteria": {
            "city": criteria["city"],
            "bedrooms": criteria["bedrooms"],
            "price": criteria["price"],
            "currency": criteria.get("currency"),
            "country": criteria.get("country"),
        },
        "search_page": page,
        "search_pages": pages,
        "search_total": total,
        "search_complete": True,
        "messages": [
            ToolMessage(content=content, tool_call_id=runtime.tool_call_id)
        ],
    }
    if matched_ids:
        update["matched_property"] = matched_ids

    return Command(update=update)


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
    semantic_search_properties,
    search_properties,
    get_property_details,
    get_minimum_priced_property,
    get_search_preferences,
    save_search_preferences,
    search_app_policy_and_license
]
