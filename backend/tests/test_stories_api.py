"""Listing stories and saving an edit."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIAPIError, AIConfigurationError
from app.api.ai import get_embedding_client
from app.main import app
from app.models import AICall, Story
from app.repositories.stories import StoryRepository
from app.services.stories import ParsedStory, StoryService, embedding_input
from tests.fakes import FakeEmbeddingClient, fake_vector


@pytest.fixture
def story_id(client: TestClient, db_session: Session, db_sink: DatabaseLogSink) -> int:
    StoryService(StoryRepository(db_session)).load(
        [ParsedStory("One", "Acme", "Old text.")], FakeEmbeddingClient(db_sink)
    )
    return db_session.scalars(select(Story.id)).one()


@pytest.fixture
def embedder(client: TestClient, db_sink: DatabaseLogSink) -> FakeEmbeddingClient:
    fake = FakeEmbeddingClient(db_sink)
    app.dependency_overrides[get_embedding_client] = lambda: fake
    return fake


def stored(session: Session, story_id: int) -> Story:
    session.expire_all()
    return session.get_one(Story, story_id)


def test_the_list_needs_no_embedding_client(client: TestClient, story_id: int) -> None:
    (story,) = client.get("/stories").json()

    assert (story["id"], story["title"], story["employer"], story["text"]) == (
        story_id,
        "One",
        "Acme",
        "Old text.",
    )
    assert "embedding" not in story


def test_saving_updates_the_row_and_its_embedding(
    client: TestClient, db_session: Session, story_id: int, embedder: FakeEmbeddingClient
) -> None:
    old_hash = stored(db_session, story_id).content_hash

    response = client.put(f"/stories/{story_id}", json={"text": "  New text.\r\n"})

    assert response.json()["text"] == "New text."
    story = stored(db_session, story_id)
    assert story.content_hash != old_hash
    expected = fake_vector(embedding_input("One", "Acme", "New text."))
    assert list(story.embedding) == pytest.approx(expected, abs=1e-6)
    assert len(db_session.scalars(select(Story)).all()) == 1


def test_saving_unchanged_text_makes_no_call(
    client: TestClient, story_id: int, embedder: FakeEmbeddingClient
) -> None:
    assert client.put(f"/stories/{story_id}", json={"text": "Old text."}).status_code == 200
    assert embedder.calls == []


def test_a_failed_call_leaves_the_story_as_it_was(
    client: TestClient, db_session: Session, story_id: int, embedder: FakeEmbeddingClient
) -> None:
    embedder.error = AIAPIError

    response = client.put(f"/stories/{story_id}", json={"text": "New text."})

    assert response.status_code == 502
    assert stored(db_session, story_id).text == "Old text."
    assert len(db_session.scalars(select(AICall)).all()) == 2


def test_an_unconfigured_key_is_a_503(client: TestClient, story_id: int) -> None:
    def unconfigured() -> None:
        raise AIConfigurationError("VOYAGE_API_KEY is not set")

    app.dependency_overrides[get_embedding_client] = unconfigured

    assert client.put(f"/stories/{story_id}", json={"text": "New."}).status_code == 503


@pytest.mark.parametrize("body", [{"text": "  "}, {"text": "x", "title": "Other"}])
def test_blank_text_and_other_fields_are_refused(
    client: TestClient, story_id: int, embedder: FakeEmbeddingClient, body: dict[str, str]
) -> None:
    assert client.put(f"/stories/{story_id}", json=body).status_code == 422
    assert embedder.calls == []


def test_an_unknown_story_is_a_404(client: TestClient, embedder: FakeEmbeddingClient) -> None:
    assert client.put("/stories/999", json={"text": "x"}).status_code == 404
