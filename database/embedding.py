from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_postgres import PGVector
import asyncio
from langchain_text_splitters import RecursiveCharacterTextSplitter
import json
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
        prop_id = prop["property_id"]
        texts = []
        metadatas = []
        if prop.get("description"):
            texts.append(prop["description"])
            metadatas.append({"property_id": prop_id, "type": "details"})

        if prop.get("amenity"):
            amenity_text = "Amenities: " + ", ".join(prop["amenity"])
            texts.append(amenity_text)
            metadatas.append({"property_id": prop_id, "type": "amenities"})
        if prop.get("policy"):
            policy_lines = []
            for category, rules in prop["policy"].items():
                formatted_cat = category.replace("_", " ").title()
                policy_lines.append(f"{formatted_cat}: {', '.join(rules)}")
            policy_text = "\n".join(policy_lines)
            texts.append(policy_text)
            metadatas.append({"property_id": prop_id, "type": "policy"})
        if texts:
            documents.extend(splitter.create_documents(texts, metadatas=metadatas))

    if documents:
        vector_store.add_documents(documents)

    print(f"Added {len(properties)} properties ({len(documents)} chunks) into the vector database.")


async def search_property(query:str):
    result=vector_store.similarity_search_with_relevance_scores(query=query,k=10)
    for doc,score in result:
        print("="*60)
        print("Doc: ")
        print(json.dumps(doc.model_dump(), indent=4))
        print("-"*60)
        print("Score : ",score)



if __name__ == "__main__":
    asyncio.run(search_property("Apartment where cats are allowed"))