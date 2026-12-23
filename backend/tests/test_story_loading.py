"""Parsing Markdown stories and loading them into the database."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIAPIError
from app.models import AICall, AIFeature, Story
from app.services.stories import ParsedStory, StoryError, parse_stories
from scripts import load_stories
from scripts.seed_content import BASE_EXPERIENCES
from tests.fakes import FakeEmbeddingClient

SAMPLES = Path(__file__).resolve().parent.parent / "stories" / "sample"


def stories(session: Session) -> list[Story]:
    return list(session.scalars(select(Story).order_by(Story.id)))


def calls(session: Session) -> list[AICall]:
    return list(session.scalars(select(AICall).order_by(AICall.id)))


def write(folder: Path, text: str) -> None:
    (folder / "a.md").write_text(text, encoding="utf-8")


def test_each_heading_is_a_story_and_the_employer_line_is_optional() -> None:
    parsed = parse_stories(
        "# Title\nignored\n## One\nEmployer: Acme\n\nDid it.\n### Detail\nMore.\n"
        "## Two\n```\n## not a heading\n```\n"
    )

    assert parsed == [
        ParsedStory("One", "Acme", "Did it.\n### Detail\nMore."),
        ParsedStory("Two", None, "```\n## not a heading\n```"),
    ]


def test_a_story_with_no_text_is_refused() -> None:
    with pytest.raises(StoryError, match="Empty"):
        parse_stories("## Empty\nEmployer: Acme\n")


def test_the_samples_load_into_six_embedded_stories_with_one_call(
    db_session: Session, db_sink: DatabaseLogSink
) -> None:
    embedder = FakeEmbeddingClient(db_sink)

    report = load_stories.load(db_session, SAMPLES, embedder)

    loaded = stories(db_session)
    assert len(report.inserted) == len(loaded) == 6
    assert all(s.embedding is not None and s.embedding_model == "fake-embedding" for s in loaded)
    assert {s.employer for s in loaded} == {job.employer for job in BASE_EXPERIENCES}
    assert [c.feature for c in calls(db_session)] == [AIFeature.EMBEDDING]
    assert embedder.calls[0][1] == "document"


def test_loading_again_embeds_nothing(db_session: Session, db_sink: DatabaseLogSink) -> None:
    load_stories.load(db_session, SAMPLES, FakeEmbeddingClient(db_sink))

    again = load_stories.load(db_session, SAMPLES, FakeEmbeddingClient(db_sink))

    assert (len(again.inserted), len(again.unchanged)) == (0, 6)
    assert len(stories(db_session)) == 6
    assert len(calls(db_session)) == 1


def test_a_changed_file_does_not_update_the_saved_story(
    db_session: Session, db_sink: DatabaseLogSink, tmp_path: Path
) -> None:
    write(tmp_path, "## One\nFirst.\n")
    load_stories.load(db_session, tmp_path, FakeEmbeddingClient(db_sink))
    write(tmp_path, "## One\nSecond.\n## Two\nNew.\n")

    report = load_stories.load(db_session, tmp_path, FakeEmbeddingClient(db_sink))

    assert (report.inserted, report.differing) == (["Two"], ["One"])
    assert [s.text for s in stories(db_session)] == ["First.", "New."]


def test_a_failed_call_saves_nothing_and_the_load_can_be_run_again(
    db_session: Session, db_sink: DatabaseLogSink
) -> None:
    with pytest.raises(AIAPIError):
        load_stories.load(db_session, SAMPLES, FakeEmbeddingClient(db_sink, error=AIAPIError))
    assert stories(db_session) == []

    load_stories.load(db_session, SAMPLES, FakeEmbeddingClient(db_sink))

    assert len(stories(db_session)) == 6
    assert [c.error is None for c in calls(db_session)] == [False, True]


@pytest.mark.parametrize("text", ["## One\na\n## One\nb\n", None])
def test_a_duplicate_or_an_empty_folder_is_refused_before_any_call(
    db_session: Session, db_sink: DatabaseLogSink, tmp_path: Path, text: str | None
) -> None:
    if text:
        write(tmp_path, text)
    embedder = FakeEmbeddingClient(db_sink)

    with pytest.raises(StoryError):
        load_stories.load(db_session, tmp_path, embedder)

    assert embedder.calls == []


def test_embedding_rows_do_not_count_as_failures_in_the_ai_metrics(
    client: TestClient, db_session: Session, db_sink: DatabaseLogSink
) -> None:
    load_stories.load(db_session, SAMPLES, FakeEmbeddingClient(db_sink))

    (row,) = client.get("/metrics/ai").json()["rows"]

    assert (row["feature"], row["calls"], row["failed_calls"]) == ("embedding", 1, 0)
