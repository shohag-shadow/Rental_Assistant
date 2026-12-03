import asyncio
import json
from pathlib import Path

from pydantic import ValidationError

from database.db import AsyncSessionLocal, engine
from api.models.base import Base
from api.models.property.model import Property
from api.models.property.schema import PropertyCreate


async def load_and_seed_properties(json_path: str = "app_data/properties.json") -> None:
    file_path = Path(json_path)
    if not file_path.exists():
        print(f"Error: File '{json_path}' not found.")
        return

    # 1. Load raw JSON data
    with file_path.open("r", encoding="utf-8") as f:
        raw_items = json.load(f)

    if not isinstance(raw_items, list):
        print("Error: JSON root must be a list of property objects.")
        return

    # 2. Validate every record with Pydantic before touching the DB
    valid_properties: list[Property] = []
    for index, item in enumerate(raw_items, start=1):
        try:
            validated = PropertyCreate(**item)
            # model_dump() converts strings/floats into proper Decimal/dict/list types
            valid_properties.append(Property(**validated.model_dump()))
        except ValidationError as exc:
            print(f"Skipping invalid record at index {index}:\n{exc}\n")

    if not valid_properties:
        print("No valid records to insert.")
        return

    # 3. Ensure tables exist and bulk-insert into PostgreSQL
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        session.add_all(valid_properties)
        await session.commit()
        print(f"Successfully inserted {len(valid_properties)} properties into PostgreSQL.")

    # Dispose engine cleanly so the standalone script exits without hanging
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(load_and_seed_properties())
