import asyncio

import pytest
from pydantic import SecretStr

from database import embedding
from database.rebuild_embeddings import (
    main as rebuild_embeddings_main,
    validate_daily_embedding_budget,
)


def test_gemini_embedding_configuration(monkeypatch):
    received = {}

    class FakeGeminiEmbeddings:
        def __init__(self, **kwargs):
            received.update(kwargs)

    monkeypatch.setattr(embedding, "RateLimitedGeminiEmbeddings", FakeGeminiEmbeddings)
    monkeypatch.setattr(embedding.settings, "google_api_key", SecretStr("test-gemini-key"))
    monkeypatch.setattr(embedding.settings, "embedding_model", "gemini-embedding-001")
    monkeypatch.setattr(embedding.settings, "embedding_dimensions", 768)
    embedding.get_embeddings.cache_clear()
    try:
        result = embedding.get_embeddings()
    finally:
        embedding.get_embeddings.cache_clear()

    assert isinstance(result, FakeGeminiEmbeddings)
    assert received == {
        "model": "gemini-embedding-001",
        "google_api_key": "test-gemini-key",
        "output_dimensionality": 768,
    }


def test_gemini_documents_are_batched_at_ninety(monkeypatch):
    batches = []

    async def reserve_quota(self, count):
        batches.append(count)

    async def embed_documents(self, texts, **kwargs):
        return [[0.0] * 768 for _ in texts]

    monkeypatch.setattr(
        embedding.RateLimitedGeminiEmbeddings, "_reserve_quota", reserve_quota
    )
    monkeypatch.setattr(
        embedding.GoogleGenerativeAIEmbeddings, "aembed_documents", embed_documents
    )
    embeddings = embedding.RateLimitedGeminiEmbeddings(
        model="gemini-embedding-001",
        google_api_key="test-gemini-key",
        output_dimensionality=768,
    )

    result = asyncio.run(embeddings.aembed_documents(["text"] * 181))

    assert batches == [90, 90, 1]
    assert len(result) == 181


def test_gemini_embedding_requires_api_key(monkeypatch):
    monkeypatch.setattr(embedding.settings, "google_api_key", None)
    embedding.get_embeddings.cache_clear()
    try:
        with pytest.raises(ValueError, match="GOOGLE_API_KEY is required"):
            embedding.get_embeddings()
    finally:
        embedding.get_embeddings.cache_clear()


def test_rebuild_requires_explicit_confirmation(monkeypatch):
    monkeypatch.setattr(
        "database.rebuild_embeddings.rebuild_embeddings",
        lambda: pytest.fail("database rebuild must not start without --confirm"),
    )

    with pytest.raises(SystemExit) as exc:
        rebuild_embeddings_main([])

    assert exc.value.code == 2


def test_rebuild_budget_includes_probe_and_keeps_quota_buffer():
    assert validate_daily_embedding_budget(899) == 900

    with pytest.raises(ValueError, match="safe daily limit of 900"):
        validate_daily_embedding_budget(900)
