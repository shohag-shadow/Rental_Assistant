"""Gemini API embeddings and pgvector search helpers.

The embedding model runs remotely. The extension is created by
database.init_db, which is why create_extension stays False here.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from functools import lru_cache
from typing import ClassVar

from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import PrivateAttr
from sqlalchemy import text

from database.db import engine
from settings import settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = settings.vector_collection


class RateLimitedGeminiEmbeddings(GoogleGenerativeAIEmbeddings):
    _quota_events: deque[tuple[float, int]] = PrivateAttr(default_factory=deque)
    _quota_lock: asyncio.Lock = PrivateAttr(default_factory=asyncio.Lock)
    _requests_per_minute: ClassVar[int] = 90
    _quota_window_seconds: ClassVar[float] = 60.0

    async def _reserve_quota(self, count: int) -> None:
        if count > self._requests_per_minute:
            raise ValueError(
                f"Embedding batch size cannot exceed {self._requests_per_minute}."
            )

        loop = asyncio.get_running_loop()
        async with self._quota_lock:
            while True:
                now = loop.time()
                while (
                    self._quota_events
                    and now - self._quota_events[0][0] >= self._quota_window_seconds
                ):
                    self._quota_events.popleft()

                used = sum(size for _, size in self._quota_events)
                if used + count <= self._requests_per_minute:
                    self._quota_events.append((now, count))
                    return

                wait_seconds = (
                    self._quota_events[0][0] + self._quota_window_seconds - now
                )
                logger.info(
                    "Waiting %.1fs for Gemini quota (%d/%d inputs per minute).",
                    wait_seconds,
                    used,
                    self._requests_per_minute,
                )
                await asyncio.sleep(wait_seconds)

    async def aembed_documents(
        self,
        texts: list[str],
        *,
        batch_size: int = 100,
        task_type: str | None = None,
        titles: list[str] | None = None,
        output_dimensionality: int | None = None,
    ) -> list[list[float]]:
        if batch_size < 1:
            raise ValueError("batch_size must be greater than zero.")
        batch_size = min(batch_size, self._requests_per_minute)

        embeddings: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            batch_titles = titles[start : start + batch_size] if titles else None
            await self._reserve_quota(len(batch))
            embeddings.extend(
                await super().aembed_documents(
                    batch,
                    batch_size=len(batch),
                    task_type=task_type,
                    titles=batch_titles,
                    output_dimensionality=output_dimensionality,
                )
            )
        return embeddings

    async def aembed_query(
        self,
        text: str,
        *,
        task_type: str | None = None,
        title: str | None = None,
        output_dimensionality: int | None = None,
    ) -> list[float]:
        await self._reserve_quota(1)
        return await super().aembed_query(
            text,
            task_type=task_type,
            title=title,
            output_dimensionality=output_dimensionality,
        )


@lru_cache(maxsize=1)
def get_embeddings() -> RateLimitedGeminiEmbeddings:
    if settings.google_api_key is None:
        raise ValueError("GOOGLE_API_KEY is required for Gemini embeddings.")

    logger.info(
        "Configuring Gemini embedding model %s (%d dimensions).",
        settings.embedding_model,
        settings.embedding_dimensions,
    )
    return RateLimitedGeminiEmbeddings(
        model=settings.embedding_model,
        google_api_key=settings.google_api_key.get_secret_value(),
        output_dimensionality=settings.embedding_dimensions,
    )


@lru_cache(maxsize=1)
def get_vector_store() -> PGVector:
    return PGVector(
        embeddings=get_embeddings(),
        embedding_length=settings.embedding_dimensions,
        collection_name=settings.vector_collection,
        connection=settings.sqlalchemy_database_url,
        use_jsonb=True,
        async_mode=True,
        create_extension=False,
        engine_args={
            "pool_pre_ping": True,
            "pool_size": settings.database_pool_size,
            "max_overflow": settings.database_max_overflow,
            "pool_recycle": settings.database_pool_recycle,
        },
    )


@lru_cache(maxsize=1)
def get_splitter() -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=settings.embedding_chunk_size,
        chunk_overlap=settings.embedding_chunk_overlap,
    )


async def ensure_vector_store_ready() -> None:
    """Create the langchain_pg_* tables and collection if missing."""
    await get_vector_store().acreate_collection()


async def _vector_table_exists() -> bool:
    async with engine.connect() as conn:
        exists = await conn.scalar(text("SELECT to_regclass('public.langchain_pg_embedding')"))
    return exists is not None


async def delete_property_chunks(property_ids: list[str]) -> int:
    """Delete chunks for the given property ids so re-imports replace them."""
    if not property_ids or not await _vector_table_exists():
        return 0

    async with engine.begin() as conn:
        result = await conn.execute(
            text(
                """
                DELETE FROM langchain_pg_embedding e
                USING langchain_pg_collection c
                WHERE e.collection_id = c.uuid
                  AND c.name = :collection
                  AND e.cmetadata->>'property_id' = ANY(:property_ids)
                """
            ),
            {
                "collection": settings.vector_collection,
                "property_ids": list(property_ids),
            },
        )
        return result.rowcount or 0


async def delete_chunks_by_type(document_types: list[str]) -> int:
    """Delete policy/license chunks before re-indexing."""
    if not document_types or not await _vector_table_exists():
        return 0

    async with engine.begin() as conn:
        result = await conn.execute(
            text(
                """
                DELETE FROM langchain_pg_embedding e
                USING langchain_pg_collection c
                WHERE e.collection_id = c.uuid
                  AND c.name = :collection
                  AND e.cmetadata->>'type' = ANY(:document_types)
                """
            ),
            {
                "collection": settings.vector_collection,
                "document_types": list(document_types),
            },
        )
        return result.rowcount or 0


def create_property_documents(properties: list[dict]) -> list[Document]:
    documents = []
    splitter = get_splitter()

    for prop in properties:
        base_metadata = {
            "property_id": prop["property_id"],
            "city": prop["city"].lower(),
            "bedrooms": int(prop["number_of_bedrooms"]),
            "bathrooms": int(prop["number_of_bathrooms"]),
            "rent": int(prop["rent"]),
        }

        texts: list[str] = []
        metadatas: list[dict] = []

        if prop.get("description"):
            texts.append(prop["description"])
            metadatas.append({**base_metadata, "type": "details"})

        if prop.get("amenity"):
            amenity_text = "Amenities: " + ", ".join(prop["amenity"])
            texts.append(amenity_text)
            metadatas.append({**base_metadata, "type": "amenities"})

        if prop.get("policy"):
            policy_lines = []
            for category, rules in prop["policy"].items():
                formatted_cat = category.replace("_", " ").title()
                policy_lines.append(f"{formatted_cat}: {', '.join(rules)}")
            policy_text = "\n".join(policy_lines)
            texts.append(policy_text)
            metadatas.append({**base_metadata, "type": "policy"})

        if texts:
            documents.extend(splitter.create_documents(texts, metadatas=metadatas))
    return documents


async def add_property_embedding(properties: list[dict]) -> int:
    """Embed description, amenities and policy for each property."""
    documents = create_property_documents(properties)
    if not documents:
        logger.info("No embeddable content found for %d properties.", len(properties))
        return 0

    removed = await delete_property_chunks([prop["property_id"] for prop in properties])
    await get_vector_store().aadd_documents(documents)
    logger.info(
        "Indexed %d properties (%d chunks, %d stale chunks replaced).",
        len(properties),
        len(documents),
        removed,
    )
    return len(documents)


def create_policy_and_license_documents(
    policy: list[Document], license: list[Document]
) -> list[Document]:
    for document in policy:
        document.metadata["type"] = "privacy"
    for document in license:
        document.metadata["type"] = "license"

    return get_splitter().split_documents([*license, *policy])


async def add_policy_and_license_embedding(policy, license) -> int:
    """Embed the privacy policy and license agreement, replacing old chunks."""
    documents = create_policy_and_license_documents(policy, license)
    if not documents:
        logger.info("No policy/license content to embed.")
        return 0

    removed = await delete_chunks_by_type(["privacy", "license"])
    await get_vector_store().aadd_documents(documents=documents)
    logger.info(
        "Indexed %d policy/license chunks (%d stale chunks replaced).",
        len(documents),
        removed,
    )
    return len(documents)


async def search_property(
    query: str,
    bedrooms: int,
    bathrooms: int,
    max_rent: int,
    city: str,
    limit: int = 10,
):
    metadata_filter = {
        "$and": [
            {"city": {"$eq": city.lower()}},
            {"bedrooms": {"$eq": bedrooms}},
            {"bathrooms": {"$eq": bathrooms}},
            {"rent": {"$lte": max_rent}},
        ]
    }
    return await get_vector_store().asimilarity_search_with_relevance_scores(
        query=query,
        k=limit,
        filter=metadata_filter,
    )


async def search_policy_and_license(query: str):
    metadata_filter = {
        "$or": [
            {"type": {"$eq": "privacy"}},
            {"type": {"$eq": "license"}},
        ]
    }
    return await get_vector_store().asimilarity_search_with_relevance_scores(
        query=query,
        k=10,
        filter=metadata_filter,
    )
