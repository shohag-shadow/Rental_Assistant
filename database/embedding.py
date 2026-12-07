from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_postgres import PGVector
import asyncio
from langchain_text_splitters import RecursiveCharacterTextSplitter
CONNECTION_STRING = "postgresql+psycopg://app:app@localhost:5432/rental_property"
COLLECTION_NAME = "rental_listings"

print("Loading embedding model on CPU...")
embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    model_kwargs={"device": "cpu"},
    encode_kwargs={"normalize_embeddings": True},
)

vector_store = PGVector(
    embeddings=embeddings,
    collection_name=COLLECTION_NAME,
    connection=CONNECTION_STRING,
    use_jsonb=True,
)


vector_store = PGVector(
    embeddings=embeddings,
    collection_name=COLLECTION_NAME,
    connection=CONNECTION_STRING,
    use_jsonb=True,
)

splitter=RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=50
    )
async def add_property_embedding(properties):
    documents = []

    for prop in properties:
        base_metadata = {
            "property_id": prop["property_id"],
            "city":prop["city"].lower(),
            "bedrooms": int(prop["number_of_bedrooms"]),
            "bathrooms": int(prop["number_of_bathrooms"]),
            "rent": int(prop["rent"]),
        }

        texts = []
        metadatas = []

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
    if documents:
        vector_store.add_documents(documents)
    print(f"Added {len(properties)} properties ({len(documents)} chunks) into the vector database.")

async def add_policy_and_license_embedding(policy,license):
    for document in policy: document.metadata["type"]="privacy"
    for document in license: document.metadata["type"]="lecense"
    documents=splitter.split_documents([*license,*policy])
    if documents:
        vector_store.add_documents(documents=documents)
    print(f"Added policy and license agreement in vector database")


async def search_property(
    query: str,
    bedrooms: int,
    bathrooms: int,
    max_rent: int,
    city:str,
    limit: int=10
):
    metadata_filter = {
        "$and": [
            {"city":{"$eq":city.lower()}},
            {"bedrooms": {"$eq": bedrooms}},
            {"bathrooms": {"$eq": bathrooms}},
            {"rent": {"$lte": max_rent}},
        ]
    }
    result = vector_store.similarity_search_with_relevance_scores(
        query=query,
        k=limit,
        filter=metadata_filter,
    )
    return result

async def search_policy_and_license(query:str):
    metadata_filter={
        "$or":[
            {"type":{"$eq":"privacy"}},
            {"type":{"$eq":"license"}}
        ]
    }
    result=vector_store.similarity_search_with_relevance_scores(
        query=query,
        k=10,
        filter=metadata_filter
    )
    return result


async def main():
    results = await search_property(
        query="Apartment where cats are allowed",
        bedrooms=2,
        bathrooms=1,
        max_rent=15000,
        city="KHULNA"
    )

    if not results:
        print("No matching properties found.")
        return

    for doc, score in results:
        print("=" * 60)
        print(f"Score: {score:.4f}")
        print(f"Metadata: {doc.metadata}")
        print(f"Content:\n{doc.page_content}")


if __name__ == "__main__":
    asyncio.run(main())
