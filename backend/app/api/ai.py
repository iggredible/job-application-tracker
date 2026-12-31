from app.ai.client import AnthropicAIClient
from app.ai.embeddings import EmbeddingClient, VoyageEmbeddingClient
from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIClient, AIConfigurationError
from app.core.config import get_settings
from app.core.db import get_session_factory
from app.services.story_sources import SEARCH_TIMEOUT_SECONDS


def get_ai_client() -> AIClient:
    """FastAPI dependency that provides the AI client. Tests override it with FakeAIClient.

    The model and key come from the environment. The log sink writes `ai_calls` in its own
    transaction, so a rollback in the request does not remove the row.
    """
    return AnthropicAIClient.from_settings(get_settings(), DatabaseLogSink(get_session_factory()))


def get_embedding_client() -> EmbeddingClient:
    """FastAPI dependency that provides the embedding client. Tests override it with
    FakeEmbeddingClient."""
    return VoyageEmbeddingClient.from_settings(
        get_settings(), DatabaseLogSink(get_session_factory())
    )


def get_story_embedder() -> EmbeddingClient | None:
    """The embedding client for tailoring's story search, or None when it is not configured: a
    missing key must not block a draft. Tests override it."""
    try:
        return VoyageEmbeddingClient.from_settings(
            get_settings(),
            DatabaseLogSink(get_session_factory()),
            timeout=SEARCH_TIMEOUT_SECONDS,
        )
    except AIConfigurationError:
        return None
