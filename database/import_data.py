"""Seed properties and embedding documents.

    python -m database.import_data                 # properties + policy documents
    python -m database.import_data --skip-vectors  # SQL rows only
    python -m database.import_data --properties-only

Rows are upserted by property_id and vector chunks are replaced, so it is safe
to run more than once. The web app never runs this on startup.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from api.models.property.model import Property
from api.models.property.schema import PropertyCreate
from database.embedding import add_policy_and_license_embedding, add_property_embedding
from settings import settings, setup_logging

logger = logging.getLogger(__name__)


def _resolve_path(path: str | Path | None, default_name: str) -> Path:
    candidate = Path(path) if path else settings.seed_path / default_name
    if not candidate.is_absolute() and not candidate.exists():
        candidate = settings.seed_path / candidate
    return candidate


def load_valid_properties(json_path: Path) -> dict[str, dict]:
    """Validate the seed file. Later records win for a repeated property id."""
    if not json_path.exists():
        raise FileNotFoundError(f"Property seed file not found: {json_path}")

    with json_path.open("r", encoding="utf-8") as handle:
        raw_items = json.load(handle)

    if not isinstance(raw_items, list):
        raise ValueError(f"JSON root must be a list of property objects: {json_path}")

    valid_properties: dict[str, dict] = {}
    skipped = 0
    for index, item in enumerate(raw_items, start=1):
        try:
            validated = PropertyCreate(**item)
        except ValidationError as exc:
            skipped += 1
            logger.warning("Skipping invalid record at index %d: %s", index, exc)
            continue
        valid_properties[validated.property_id] = validated.model_dump()

    if skipped:
        logger.warning("Skipped %d invalid record(s).", skipped)
    logger.info("Validated %d properties from %s.", len(valid_properties), json_path)
    return valid_properties


async def seed_properties(rows: list[dict]) -> None:
    from api.models.base import Base
    from database.db import AsyncSessionLocal, engine

    if not rows:
        logger.warning("No valid records to insert.")
        return

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)

    statement = insert(Property).values(rows)
    update_columns = {
        column: getattr(statement.excluded, column)
        for column in rows[0]
        if column != "property_id"
    }

    async with AsyncSessionLocal() as session:
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=[Property.property_id],
                set_=update_columns,
            )
        )
        await session.commit()

    logger.info("Inserted or updated %d properties in PostgreSQL.", len(rows))


async def load_and_seed_properties(
    json_path: str | Path | None = None, *, embed: bool = True
) -> list[str]:
    from database.db import engine

    path = _resolve_path(json_path, "properties.json")
    valid_properties = load_valid_properties(path)
    rows = list(valid_properties.values())
    property_ids = [row["property_id"] for row in rows]

    await seed_properties(rows)
    if embed and rows:
        await add_property_embedding(rows)
    await engine.dispose()
    return property_ids


async def load_license_and_agreement(
    data_dir: str | Path | None = None, *, embed: bool = True
) -> None:
    from database.db import engine

    directory = Path(data_dir) if data_dir else settings.seed_path
    if not directory.is_absolute():
        directory = settings.seed_path / directory

    license_path = directory / "license_agreement.txt"
    policy_path = directory / "privacy_policy.pdf"

    missing = [str(path) for path in (license_path, policy_path) if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing policy documents: {', '.join(missing)}")

    license_docs = TextLoader(str(license_path)).load()
    policy_docs = PyPDFLoader(str(policy_path)).load()

    if embed:
        await add_policy_and_license_embedding(policy_docs, license_docs)
    await engine.dispose()


async def _run(args: argparse.Namespace) -> int:
    if not args.properties_only and not args.policies_only:
        await load_and_seed_properties(args.file, embed=not args.skip_vectors)
        await load_license_and_agreement(args.data_dir, embed=not args.skip_vectors)
    elif args.properties_only:
        await load_and_seed_properties(args.file, embed=not args.skip_vectors)
    else:
        await load_license_and_agreement(args.data_dir, embed=not args.skip_vectors)
    logger.info("Seeding finished.")
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed properties and embedding documents.")
    parser.add_argument("--file", default=None, help="Path to properties.json.")
    parser.add_argument("--data-dir", default=None, help="Directory with the policy documents.")
    parser.add_argument(
        "--skip-vectors",
        action="store_true",
        help="Only write SQL rows; do not call the embedding model.",
    )
    parser.add_argument(
        "--properties-only",
        action="store_true",
        help="Import properties only.",
    )
    parser.add_argument(
        "--policies-only",
        action="store_true",
        help="Import the privacy policy and license agreement only.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    args = _parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
