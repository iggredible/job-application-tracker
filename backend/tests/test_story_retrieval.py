import pytest
from sqlalchemy.orm import sessionmaker

from app.ai.embeddings import EmbeddingResult, InputType
from app.core.config import EMBEDDING_DIMENSIONS
from app.models import Story
from app.repositories.stories import StoryRepository
from app.services.story_retrieval import (
    MAX_DISTANCE,
    EmptyPostingError,
    VectorStoryRetriever,
)
from scripts import match_stories


def vector(x: float, y: float) -> list[float]:
    """A vector in a plane, so the cosine distance between two is easy to know."""
    return [x, y] + [0.0] * (EMBEDDING_DIMENSIONS - 2)


class FixedEmbeddingClient:
    """Returns the same vector for any posting, and records each call."""

    def __init__(self, posting_vector: list[float]) -> None:
        self.posting_vector = posting_vector
        self.calls: list[tuple[list[str], InputType]] = []

    def embed(self, texts: list[str], *, input_type: InputType) -> EmbeddingResult:
        self.calls.append((texts, input_type))
        return EmbeddingResult([self.posting_vector], "fake-embedding", 1)


def add_story(
    repo: StoryRepository,
    title: str,
    embedding: list[float] | None,
    employer: str | None = None,
) -> Story:
    return repo.add(
        Story(title=title, employer=employer, text="Text.", content_hash=title, embedding=embedding)
    )


def test_the_closest_story_ranks_first(db_session):
    repo = StoryRepository(db_session)
    add_story(repo, "Far", vector(1, 2))
    add_story(repo, "Close", vector(1, 0), employer="Acme")
    add_story(repo, "Middle", vector(1, 1))
    client = FixedEmbeddingClient(vector(1, 0))

    matches = VectorStoryRetriever(repo, client).find("Ruby engineer")

    assert [m.story.title for m in matches] == ["Close", "Middle", "Far"]
    assert [m.distance for m in matches] == pytest.approx([0, 1 - 0.5**0.5, 1 - 0.2**0.5])
    assert client.calls == [(["Ruby engineer"], "query")]


def test_nearest_skips_unembedded_stories_breaks_ties_by_id_and_limits(db_session):
    repo = StoryRepository(db_session)
    add_story(repo, "No embedding", None)
    first = add_story(repo, "First", vector(1, 0))
    second = add_story(repo, "Second", vector(1, 0))
    add_story(repo, "Third", vector(0, 1))
    # Updating a row moves it in the table, so only the id can put it first again.
    repo.set_text(first, "Edited.", "edited")

    matches = repo.nearest(vector(1, 0), limit=2)

    assert [story.id for story, _ in matches] == [first.id, second.id]


def test_five_stories_by_default(db_session):
    repo = StoryRepository(db_session)
    for number in range(6):
        add_story(repo, f"Story {number}", vector(1, number / 10))

    matches = VectorStoryRetriever(repo, FixedEmbeddingClient(vector(1, 0))).find("Posting")

    assert [m.story.title for m in matches] == [f"Story {number}" for number in range(5)]


def at_distance(distance: float) -> list[float]:
    """A vector this far from `vector(1, 0)`."""
    cosine = 1 - distance
    return vector(cosine, (1 - cosine**2) ** 0.5)


def test_stories_beyond_the_cutoff_are_rejected(db_session):
    repo = StoryRepository(db_session)
    add_story(repo, "Just outside", at_distance(MAX_DISTANCE + 0.01))
    add_story(repo, "Just inside", at_distance(MAX_DISTANCE - 0.01))
    retriever = VectorStoryRetriever(repo, FixedEmbeddingClient(vector(1, 0)))

    assert [m.story.title for m in retriever.find("Posting")] == ["Just inside"]


def test_no_story_close_enough_gives_an_empty_list(db_session):
    repo = StoryRepository(db_session)
    add_story(repo, "Unrelated", vector(0, 1))
    retriever = VectorStoryRetriever(repo, FixedEmbeddingClient(vector(1, 0)))

    assert retriever.find("Posting") == []


@pytest.mark.parametrize("posting", ["", "  \n\t "])
def test_an_empty_posting_is_refused_before_embedding(db_session, posting):
    client = FixedEmbeddingClient(vector(1, 0))

    with pytest.raises(EmptyPostingError, match="empty"):
        VectorStoryRetriever(StoryRepository(db_session), client).find(posting)

    assert client.calls == []


def test_an_empty_storybank_gives_an_empty_list(db_session):
    client = FixedEmbeddingClient(vector(1, 0))

    assert VectorStoryRetriever(StoryRepository(db_session), client).find("Posting") == []


@pytest.fixture
def fake_voyage(monkeypatch, test_engine) -> FixedEmbeddingClient:
    """Run the command against the test database, with no call to Voyage."""
    client = FixedEmbeddingClient(vector(1, 0))
    monkeypatch.setattr(match_stories, "get_session_factory", lambda: sessionmaker(test_engine))
    monkeypatch.setattr(
        match_stories.VoyageEmbeddingClient, "from_settings", lambda settings, sink: client
    )
    return client


def test_command_prints_title_employer_and_distance(db_session, fake_voyage, tmp_path, capsys):
    repo = StoryRepository(db_session)
    add_story(repo, "Faster search", vector(1, 0), employer="Acme")
    add_story(repo, "Side project", vector(1, 1))
    repo.commit()
    posting = tmp_path / "posting.txt"
    posting.write_text("Search engineer")

    assert match_stories.main([str(posting)]) == 0

    assert capsys.readouterr().out == (
        "1. Faster search | Acme | 0.0000\n2. Side project | - | 0.2929\n"
    )


def test_command_says_when_there_are_no_stories(fake_voyage, tmp_path, capsys):
    posting = tmp_path / "posting.txt"
    posting.write_text("Search engineer")

    assert match_stories.main([str(posting)]) == 0

    assert capsys.readouterr().out == "No matching stories.\n"


@pytest.mark.parametrize("content", [" \n", None], ids=["empty posting", "missing file"])
def test_command_fails_with_a_short_message(fake_voyage, tmp_path, capsys, content):
    posting = tmp_path / "posting.txt"
    if content is not None:
        posting.write_text(content)

    assert match_stories.main([str(posting)]) == 1

    assert capsys.readouterr().err.startswith("No match: ")
    assert fake_voyage.calls == []
