"""The Voyage wrapper, against a stub SDK and against the real one with the network blocked."""

from typing import Any

import pytest
import voyageai
from voyageai.error import RateLimitError
from voyageai.object import EmbeddingsObject

from app.ai.embeddings import VoyageEmbeddingClient
from app.ai.sinks import InMemoryLogSink
from app.ai.types import AIAPIError, AIConfigurationError, AIValidationError
from app.core.config import EMBEDDING_DIMENSIONS, Settings
from app.models import AIFeature


class StubVoyage:
    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome
        self.requests: list[dict[str, Any]] = []

    def embed(self, texts: list[str], **kwargs: Any) -> EmbeddingsObject:
        self.requests.append({"texts": texts, **kwargs})
        if isinstance(self.outcome, Exception):
            raise self.outcome
        response = EmbeddingsObject()
        response.embeddings = self.outcome
        response.total_tokens = 7
        return response


def make_client(outcome: Any) -> tuple[VoyageEmbeddingClient, StubVoyage, InMemoryLogSink]:
    sdk, sink = StubVoyage(outcome), InMemoryLogSink()
    return VoyageEmbeddingClient(sdk, model="voyage-test", sink=sink), sdk, sink


@pytest.mark.parametrize("input_type", ["document", "query"])
def test_a_request_logs_one_row_without_the_vectors(input_type: str) -> None:
    client, sdk, sink = make_client([[0.5] * EMBEDDING_DIMENSIONS] * 2)

    result = client.embed(["a", "b"], input_type=input_type)

    assert len(result.vectors) == 2
    assert (result.model, result.ai_call_id) == ("voyage-test", 1)
    assert sdk.requests[0]["input_type"] == input_type
    assert sdk.requests[0]["model"] == "voyage-test"
    (record,) = sink.records
    assert record.feature is AIFeature.EMBEDDING
    assert record.request_json["input"] == ["a", "b"]
    assert record.response_json == {
        "count": 2,
        "dimensions": EMBEDDING_DIMENSIONS,
        "total_tokens": 7,
    }
    assert (record.input_tokens, record.error, record.schema_valid) == (7, None, True)


def test_an_api_error_is_logged_and_raised() -> None:
    client, _, sink = make_client(RateLimitError("slow down"))

    with pytest.raises(AIAPIError) as raised:
        client.embed(["a"], input_type="document")

    assert raised.value.ai_call_id == 1
    (record,) = sink.records
    assert "RateLimitError" in (record.error or "")
    assert record.response_json is None


@pytest.mark.parametrize("vectors", [[], [[0.5] * 3]])
def test_the_wrong_number_or_size_of_vectors_is_a_failure(vectors: list[list[float]]) -> None:
    client, _, sink = make_client(vectors)

    with pytest.raises(AIValidationError):
        client.embed(["a"], input_type="document")

    assert sink.records[0].schema_valid is False


@pytest.mark.parametrize(
    "settings",
    [
        Settings(voyage_api_key="", embedding_model="m"),
        Settings(voyage_api_key="k", embedding_model=""),
    ],
)
def test_a_missing_key_or_model_is_refused(settings: Settings) -> None:
    with pytest.raises(AIConfigurationError):
        VoyageEmbeddingClient.from_settings(settings, InMemoryLogSink())


def test_the_real_sdk_cannot_reach_the_network_in_tests() -> None:
    sdk = voyageai.Client(api_key="test-key", max_retries=0)

    with pytest.raises(Exception, match="a test tried to send"):
        VoyageEmbeddingClient(sdk, model="voyage-4", sink=InMemoryLogSink()).embed(
            ["a"], input_type="document"
        )
