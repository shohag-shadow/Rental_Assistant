"""pgvector search and embedding helpers.

The model and the store are built on first use, so importing the app does not
load the transformer. The extension is created by database.init_db, which is why
create_extension stays False here.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from langchain_huggingface import HuggingFaceEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import text

from database.db import engine
from settings import settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = settings.vector_collection


@lru_cache(maxsize=1)
def get_embeddings() -> HuggingFaceEmbeddings:
    logger.info(
        "Loading embedding model %s on %s", settings.embedding_model, settings.embedding_device
    )
    return HuggingFaceEmbeddings(
        model_name=settings.embedding_model,
        model_kwargs={"device": settings.embedding_device},
        encode_kwargs={"normalize_embeddings": True},
    )


@lru_cache(maxsize=1)
def get_vector_store() -> PGVector:
    return PGVector(
        embeddings=get_embeddings(),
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


async def add_property_embedding(properties: list[dict]) -> int:
    """Embed description, amenities and policy for each property.

    Chunks for the same properties are removed first, so this can be re-run
    without creating duplicates. Returns the number of chunks written.
    """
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


async def add_policy_and_license_embedding(policy, license) -> int:
    """Embed the privacy policy and license agreement, replacing old chunks."""
    for document in policy:
        document.metadata["type"] = "privacy"
    for document in license:
        document.metadata["type"] = "license"

    documents = get_splitter().split_documents([*license, *policy])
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
