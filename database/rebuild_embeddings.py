"""Replace demo listings and rebuild the PGVector tables and contents.

    python -m database.rebuild_embeddings --confirm
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert

from settings import settings, setup_logging

logger = logging.getLogger(__name__)

MAX_REBUILD_INPUTS_PER_DAY = 900


def validate_daily_embedding_budget(input_count: int) -> int:
    planned_count = input_count + 1
    if planned_count > MAX_REBUILD_INPUTS_PER_DAY:
        raise ValueError(
            f"This rebuild needs {planned_count} Gemini inputs, above the safe "
            f"daily limit of {MAX_REBUILD_INPUTS_PER_DAY}. Reduce the demo data "
            "or chunk size before clearing the existing vectors."
        )
    return planned_count


async def rebuild_embeddings() -> None:
    from api.models.property.model import Property
    from database.db import engine, verify_connection
    from database.embedding import (
        add_policy_and_license_embedding,
        add_property_embedding,
        create_policy_and_license_documents,
        create_property_documents,
        get_embeddings,
    )
    from database.import_data import load_valid_properties
    from langchain_community.document_loaders import PyPDFLoader, TextLoader

    await verify_connection()

    required_files = (
        settings.seed_path / "license_agreement.txt",
        settings.seed_path / "privacy_policy.pdf",
    )
    missing_files = [str(path) for path in required_files if not path.is_file()]
    if missing_files:
        raise FileNotFoundError(f"Missing policy documents: {', '.join(missing_files)}")

    properties = list(
        load_valid_properties(settings.seed_path / "properties.json").values()
    )
    if not properties:
        raise ValueError("No valid property records found; refusing to clear existing data.")

    license_docs = TextLoader(str(required_files[0])).load()
    policy_docs = PyPDFLoader(str(required_files[1])).load()
    property_documents = create_property_documents(properties)
    policy_documents = create_policy_and_license_documents(policy_docs, license_docs)
    planned_count = validate_daily_embedding_budget(
        len(property_documents) + len(policy_documents)
    )
    logger.info(
        "Rebuild will submit %d Gemini inputs, including the configuration check.",
        planned_count,
    )

    embeddings = get_embeddings()
    probe = await embeddings.aembed_query("embedding configuration check")
    if len(probe) != settings.embedding_dimensions:
        raise RuntimeError(
            "Gemini returned "
            f"{len(probe)} dimensions; expected {settings.embedding_dimensions}."
        )

    async with engine.begin() as conn:
        await conn.execute(text("DROP TABLE IF EXISTS langchain_pg_embedding"))
        await conn.execute(text("DROP TABLE IF EXISTS langchain_pg_collection"))
        await conn.execute(delete(Property))
        await conn.execute(insert(Property).values(properties))

    logger.warning(
        "Replaced rental_property with %d demo listings; users and chats are preserved.",
        len(properties),
    )
    try:
        property_chunks = await add_property_embedding(properties)
        policy_chunks = await add_policy_and_license_embedding(policy_docs, license_docs)
    finally:
        await engine.dispose()

    logger.info(
        "Embedding rebuild complete: %d properties, %d property chunks, and "
        "%d policy/license chunks indexed.",
        len(properties),
        property_chunks,
        policy_chunks,
    )


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    parser = argparse.ArgumentParser(
        description="Replace demo listings and rebuild the PGVector index."
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help=(
            "Confirm replacing rental_property with app_data/properties.json and "
            "deleting all existing PGVector collections."
        ),
    )
    args = parser.parse_args(argv)
    if not args.confirm:
        parser.error("this replaces demo listings and drops PGVector tables; pass --confirm")

    asyncio.run(rebuild_embeddings())
    return 0


if __name__ == "__main__":
    sys.exit(main())
