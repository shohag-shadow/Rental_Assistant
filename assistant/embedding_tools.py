from langchain_core.tools import ToolException, tool
from pydantic import BaseModel, Field
from sqlalchemy import select

from database.embedding import search_property
from database.db import AsyncSessionLocal
from api.models.property.model import Property

from database.embedding import search_policy_and_license

def _summary(prop: Property) -> str:
    """One-line property description used inside tool messages."""
    return (
        f"{prop.property_id} | {prop.name} | {prop.city}, {prop.country} | "
        f"{prop.number_of_bedrooms} bed / {prop.number_of_bathrooms} bath | "
        f"{prop.rent} {prop.currency}/month"
    )

class SemanticSearchInput(BaseModel):
    query: str = Field(
        min_length=2,
        description="Natural language description of desired amenities, policies, or property details (e.g., 'cats allowed, generator backup, quiet apartment').",
    )
    city: str = Field(
        min_length=2,
        max_length=50,
        description="City to search in (e.g., 'Dhaka', 'Rajshahi', 'Chattogram').",
    )
    bedrooms: int = Field(
        ge=1,
        le=20,
        description="Exact number of bedrooms required.",
    )
    bathrooms: int = Field(
        ge=1,
        le=20,
        description="Exact number of bathrooms required.",
    )
    max_rent: int = Field(
        ge=1,
        le=10_000_000,
        description="Maximum monthly rent budget.",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Maximum number of unique properties to return (default 10).",
    )


@tool(args_schema=SemanticSearchInput)
async def semantic_search_properties(
    query: str,
    city: str,
    bedrooms: int,
    bathrooms: int,
    max_rent: int,
    limit: int = 10,
) -> str:
    """Semantically search rental properties by description, amenities, and policies, filtered by city, exact bedrooms, exact bathrooms, and maximum rent."""
    print("semantic search used")
    if not query.strip() or not city.strip():
        raise ToolException("Both 'query' and 'city' must be non-empty.")

    # Fetch extra chunks (limit * 3) because each property has up to 3 chunks (details, amenities, policy)
    results = await search_property(
        query=query.strip(),
        bedrooms=bedrooms,
        bathrooms=bathrooms,
        max_rent=max_rent,
        city=city.strip(),
        limit=limit * 3,
    )

    if not results:
        return (
            f"No properties matched '{query}' in {city} with {bedrooms} bedroom(s), "
            f"{bathrooms} bathroom(s), and rent <= {max_rent}."
        )

    # Deduplicate property_ids while tracking highest relevance score and matched snippets
    best_scores: dict[str, float] = {}
    matched_reasons: dict[str, list[str]] = {}
    for doc, score in results:
        pid = doc.metadata.get("property_id")
        if not pid:
            continue
        if pid not in best_scores or score > best_scores[pid]:
            best_scores[pid] = score
        matched_reasons.setdefault(pid, []).append(
            f"[{doc.metadata.get('type', 'info')}] {doc.page_content}"
        )

    ordered_ids = sorted(
        best_scores.keys(),
        key=lambda pid: best_scores[pid],
        reverse=True,
    )[:limit]

    async with AsyncSessionLocal() as session:
        stmt = select(Property).where(Property.property_id.in_(ordered_ids))
        db_result = await session.execute(stmt)
        properties_by_id = {
            prop.property_id: prop for prop in db_result.scalars().all()
        }

    ordered_properties = [
        properties_by_id[pid] for pid in ordered_ids if pid in properties_by_id
    ]

    if not ordered_properties:
        return "Matching property IDs were found in the vector index, but none exist in the database."

    formatted_output = []
    for prop in ordered_properties:
        score = best_scores[prop.property_id]
        snippets = "\n  ".join(matched_reasons[prop.property_id])
        formatted_output.append(
            f"{_summary(prop)} (Relevance Score: {score:.4f})\n"
            f"  Matched Chunks:\n  {snippets}"
        )

    return "\n\n---\n\n".join(formatted_output)


semantic_search_properties.handle_tool_error = True




class AppPolicyAndLicenseInput(BaseModel):
    query: str = Field(
        min_length=2,
        description="Question or keywords about the app's privacy policy, user data handling, terms of service, or license agreement.",
    )


@tool(args_schema=AppPolicyAndLicenseInput)
async def search_app_policy_and_license(query: str) -> str:
    """Search the app's Privacy Policy and License Agreement (Terms of Use) to answer questions about user privacy, data usage, permissions, or licensing terms."""
    print("policy and agrrement search used")
    if not query.strip():
        raise ToolException("Search query cannot be empty.")

    results = await search_policy_and_license(query=query.strip())

    if not results:
        return f"No relevant sections found in the app's Privacy Policy or License Agreement for '{query}'."

    formatted_results = []
    for doc, score in results:
        meta = doc.metadata
        doc_type = meta.get("type", "document").replace("_", " ").title()
        section = meta.get("section") or meta.get("title")
        header = f"[{doc_type}]" + (f" Section: {section}" if section else "")

        formatted_results.append(
            f"{header} (Relevance Score: {score:.4f})\n"
            f"{doc.page_content}"
        )

    return "\n\n---\n\n".join(formatted_results)


search_app_policy_and_license.handle_tool_error = True

