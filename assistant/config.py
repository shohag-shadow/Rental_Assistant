"""Chat model construction, kept lazy so imports do not need credentials."""

from functools import lru_cache

from langchain.chat_models import init_chat_model

from settings import settings


@lru_cache(maxsize=1)
def get_llm():
    return init_chat_model(
        model=settings.model,
        model_provider=settings.model_provider,
        base_url=settings.base_url or None,
        api_key=settings.api_key or None,
        temperature=settings.model_temperature,
        timeout=settings.model_timeout_seconds,
    )
