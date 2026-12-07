import asyncio
import json
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert

from api.models.property.model import Property
from api.models.property.schema import PropertyCreate
from database.embedding import add_property_embedding,add_policy_and_license_embedding
from langchain_community.document_loaders import TextLoader,PyPDFLoader

async def load_and_seed_properties(json_path: str = "app_data/properties.json") -> None:
    # Imported here because database.db builds its async checkpointer from the
    # running event loop, which does not exist at module import time.
    from database.db import AsyncSessionLocal, engine
    from api.models.base import Base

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

    # 2. Validate every record with Pydantic before touching the DB.
    #    Keyed by property_id so a duplicated id in the file cannot break the upsert.
    valid_properties: dict[str, dict] = {}
    for index, item in enumerate(raw_items, start=1):
        try:
            validated = PropertyCreate(**item)
            # model_dump() converts strings/floats into proper Decimal/dict/list types
            valid_properties[validated.property_id] = validated.model_dump()
        except ValidationError as exc:
            print(f"Skipping invalid record at index {index}:\n{exc}\n")

    if not valid_properties:
        print("No valid records to insert.")
        return

    # 3. Ensure tables exist, then insert-or-update so re-seeding is safe
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    rows = list(valid_properties.values())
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
        print(f"Successfully inserted or updated {len(rows)} properties in PostgreSQL.")

    # Dispose engine cleanly so the standalone script exits without hanging
    await engine.dispose()
    await add_property_embedding(rows)


async def load_license_and_agreement(json_path:str="app_data") -> None:
    
    license_file_path=json_path+"/license_agreement.txt"
    policy_file_path=json_path+"/privacy_policy.pdf"
    license_docs = TextLoader(license_file_path).load()
    policy_docs = PyPDFLoader(policy_file_path).load()
    await add_policy_and_license_embedding(policy_docs,license_docs)

async def main():
    await load_and_seed_properties()
    await load_license_and_agreement()

if __name__ == "__main__":
    asyncio.run(main())
