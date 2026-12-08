"""Rebuild only the PGVector tables and their contents.

    python -m database.rebuild_embeddings --confirm
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from sqlalchemy import select, text

from settings import settings, setup_logging

logger = logging.getLogger(__name__)


async def rebuild_embeddings() -> None:
    from api.models.property.model import Property
    from database.db import AsyncSessionLocal, engine, verify_connection
    from database.embedding import add_property_embedding, get_embeddings
    from database.import_data import load_license_and_agreement

    await verify_connection()

    required_files = (
        settings.seed_path / "license_agreement.txt",
        settings.seed_path / "privacy_policy.pdf",
    )
    missing_files = [str(path) for path in required_files if not path.is_file()]
    if missing_files:
        raise FileNotFoundError(f"Missing policy documents: {', '.join(missing_files)}")

    async with AsyncSessionLocal() as session:
        records = (await session.scalars(select(Property))).all()
        properties = [
            {
                "property_id": record.property_id,
                "city": record.city,
                "number_of_bedrooms": record.number_of_bedrooms,
                "number_of_bathrooms": record.number_of_bathrooms,
                "rent": record.rent,
                "description": record.description,
                "amenity": record.amenity or [],
                "policy": record.policy or {},
            }
            for record in records
        ]

    embeddings = get_embeddings()
    probe = await asyncio.to_thread(embeddings.embed_query, "embedding configuration check")
    if len(probe) != settings.embedding_dimensions:
        raise RuntimeError(
            "Gemini returned "
            f"{len(probe)} dimensions; expected {settings.embedding_dimensions}."
        )

    async with engine.begin() as conn:
        await conn.execute(text("DROP TABLE IF EXISTS langchain_pg_embedding"))
        await conn.execute(text("DROP TABLE IF EXISTS langchain_pg_collection"))

    logger.warning(
        "Rebuilding vector data for %d existing properties; app records are preserved.",
        len(properties),
    )
    try:
        property_chunks = await add_property_embedding(properties)
        await load_license_and_agreement(embed=True)
    finally:
        await engine.dispose()

    logger.info(
        "Embedding rebuild complete: %d properties and %d property chunks indexed.",
        len(properties),
        property_chunks,
    )


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    parser = argparse.ArgumentParser(
        description="Drop and rebuild PGVector tables without deleting app records."
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Confirm deletion of the existing PGVector tables and all their collections.",
    )
    args = parser.parse_args(argv)
    if not args.confirm:
        parser.error("this deletes PGVector tables; pass --confirm to proceed")

    asyncio.run(rebuild_embeddings())
    return 0


if __name__ == "__main__":
    sys.exit(main())
