"""The one place that calls Voyage AI for embeddings.

Every request writes exactly one log record, success or failure, through the same `LogSink` as
the Anthropic wrapper. The record holds the input texts and counts, never the vectors.
"""

import time
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

import voyageai
from voyageai.error import VoyageError

from app.ai.types import (
    AIAPIError,
    AICallRecord,
    AIConfigurationError,
    AIValidationError,
    LogSink,
)
from app.core.config import EMBEDDING_DIMENSIONS, Settings
from app.models import AIFeature

# The version of the request's shape, for the `prompt_version` column. There is no prompt.
REQUEST_VERSION = "v1"
TIMEOUT_SECONDS = 60
MAX_ERROR_LENGTH = 2000

InputType = Literal["document", "query"]


@dataclass(frozen=True)
class EmbeddingResult:
    """One vector per input text, in the same order, the model and the id of the log row."""

    vectors: list[list[float]]
    model: str
    ai_call_id: int


@runtime_checkable
class EmbeddingClient(Protocol):
    def embed(self, texts: list[str], *, input_type: InputType) -> EmbeddingResult:
        """Make one request. Logs one row whether it works or not. On failure, raises an
        AIError."""
        ...


class VoyageEmbeddingClient:
    def __init__(self, sdk: voyageai.Client, *, model: str, sink: LogSink) -> None:
        self.sdk = sdk
        self.model = model
        self.sink = sink

    @classmethod
    def from_settings(
        cls, settings: Settings, sink: LogSink, *, timeout: float = TIMEOUT_SECONDS
    ) -> "VoyageEmbeddingClient":
        """The key and model come from the environment (VOYAGE_API_KEY, EMBEDDING_MODEL)."""
        api_key = settings.voyage_api_key.get_secret_value()
        if not api_key:
            raise AIConfigurationError("VOYAGE_API_KEY is not set")
        if not settings.embedding_model:
            raise AIConfigurationError("EMBEDDING_MODEL is not set")
        # No retries: one request is one log row.
        sdk = voyageai.Client(api_key=api_key, max_retries=0, timeout=timeout)
        return cls(sdk, model=settings.embedding_model, sink=sink)

    def embed(self, texts: list[str], *, input_type: InputType) -> EmbeddingResult:
        request: dict[str, Any] = {
            "model": self.model,
            "input": list(texts),
            "input_type": input_type,
            # A text that is too long is an error, not something to cut off silently.
            "truncation": False,
            "output_dimension": EMBEDDING_DIMENSIONS,
        }

        def log(
            *,
            latency_ms: int,
            total_tokens: int | None = None,
            error: str | None = None,
        ) -> int:
            return self.sink.write(
                AICallRecord(
                    application_id=None,
                    feature=AIFeature.EMBEDDING,
                    prompt_version=REQUEST_VERSION,
                    model=self.model,
                    request_json=request,
                    response_json=None
                    if error
                    else {
                        "count": len(texts),
                        "dimensions": EMBEDDING_DIMENSIONS,
                        "total_tokens": total_tokens,
                    },
                    retrieved_example_ids=[],
                    input_tokens=total_tokens,
                    output_tokens=None,
                    estimated_cost=None,  # MODEL_PRICES has no embedding price
                    latency_ms=latency_ms,
                    schema_valid=error is None,
                    stop_reason=None,
                    error=error[:MAX_ERROR_LENGTH] if error else None,
                )
            )

        started = time.perf_counter()
        try:
            response = self.sdk.embed(
                request["input"],
                model=self.model,
                input_type=input_type,
                truncation=False,
                output_dimension=EMBEDDING_DIMENSIONS,
            )
        except VoyageError as exc:
            message = f"api_error: {type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH]
            raise AIAPIError(message, log(latency_ms=_elapsed_ms(started), error=message)) from exc
        latency_ms = _elapsed_ms(started)

        vectors = [[float(x) for x in vector] for vector in response.embeddings]
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
            message = (
                f"validation_error: expected {len(texts)} vectors of {EMBEDDING_DIMENSIONS} numbers"
            )
            ai_call_id = log(
                latency_ms=latency_ms, total_tokens=response.total_tokens, error=message
            )
            raise AIValidationError(message, ai_call_id)

        ai_call_id = log(latency_ms=latency_ms, total_tokens=response.total_tokens)
        return EmbeddingResult(vectors=vectors, model=self.model, ai_call_id=ai_call_id)


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
