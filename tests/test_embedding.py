import pytest
from pydantic import SecretStr

from database import embedding
from database.rebuild_embeddings import main as rebuild_embeddings_main


def test_gemini_embedding_configuration(monkeypatch):
    received = {}

    class FakeGeminiEmbeddings:
        def __init__(self, **kwargs):
            received.update(kwargs)

    monkeypatch.setattr(embedding, "GoogleGenerativeAIEmbeddings", FakeGeminiEmbeddings)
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
