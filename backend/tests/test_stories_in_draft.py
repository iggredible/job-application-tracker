"""Stories in the first draft: the search, the v6 call, what is saved and how it is checked."""

import pytest
import voyageai
import voyageai.error
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.ai.embeddings import VoyageEmbeddingClient
from app.ai.schemas import (
    Experience,
    StoryExperience,
    TailoredBullet,
    TailoredResume,
    TailoredResumeWithStories,
)
from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIAPIError
from app.api import ai as api_ai
from app.api.ai import get_story_embedder
from app.core.config import Settings
from app.main import app
from app.models import Story
from app.services.generation import GivenStory
from app.services.guardrail import Flag, Support, check, current_flags
from app.services.rendering import job_heading, render_tailored_markdown
from app.services.story_sources import clean, support_of, to_plain
from tests.fakes import FakeAIClient, FakeEmbeddingClient, fake_vector
from tests.test_tailored_resumes_api import (
    APPLICATION,
    count,
    make_analysis,
    tailor,
    use_ai,
)

BASE = (
    "# Jordan Avery\n\n## Summary\nBackend engineer.\n\n## Experience\n\n"
    "### Engineer — Coldline Logistics (2021 – 2026)\n- Led a team of 5\n\n"
    "### Developer — Harbor Works (2018 – 2021)\n- Wrote reports\n\n"
    "## Skills\nRuby, PostgreSQL\n"
)
STORY_TEXT = "I put Redis in front of the database. Latency fell from 480ms to 190ms."


def output(
    *,
    coldline: list[TailoredBullet],
    harbor: list[TailoredBullet] | None = None,
    skills: list[str] | None = None,
    summary: str = "Backend engineer.",
) -> TailoredResumeWithStories:
    return TailoredResumeWithStories(
        summary=summary,
        experiences=[
            StoryExperience(
                employer="Coldline Logistics",
                title="Engineer",
                dates="2021 – 2026",
                bullets=coldline,
            ),
            StoryExperience(
                employer="Harbor Works",
                title="Developer",
                dates="2018 – 2021",
                bullets=harbor or [TailoredBullet(text="Wrote reports", story_ids=[])],
            ),
        ],
        skills=skills or ["Ruby", "PostgreSQL"],
    )


def bullet(line: str, *ids: str) -> TailoredBullet:
    return TailoredBullet(text=line, story_ids=list(ids))


CACHED = "Cut latency from 480ms to 190ms with Redis"


@pytest.fixture
def application_id(client: TestClient, db_sink: DatabaseLogSink) -> int:
    response = client.post("/applications", json=APPLICATION)
    assert response.status_code == 201, response.text
    application_id = response.json()["id"]
    make_analysis(client, db_sink, application_id, keywords=["redis"], decision="approve")
    assert client.put("/resume", json={"content_markdown": BASE}).status_code == 200
    return application_id


def add_story(
    session: Session,
    *,
    title: str = "A cache",
    employer: str | None = "Coldline Logistics",
    story_text: str = STORY_TEXT,
    near: str = APPLICATION["posting_text"],
) -> int:
    """A stored story. With `near` as the posting its distance is 0; other text is far."""
    story = Story(
        title=title,
        employer=employer,
        text=story_text,
        content_hash=title,
        embedding=fake_vector(near),
        embedding_model="fake-embedding",
    )
    session.add(story)
    session.commit()
    return story.id


def use_embedder(embedder: FakeEmbeddingClient | None) -> None:
    app.dependency_overrides[get_story_embedder] = lambda: embedder


@pytest.fixture
def embedder(client: TestClient, db_sink: DatabaseLogSink) -> FakeEmbeddingClient:
    fake = FakeEmbeddingClient(db_sink)
    use_embedder(fake)
    return fake


def fake_ai(sink: DatabaseLogSink, reply) -> FakeAIClient:
    fake = FakeAIClient(sink, output=reply)
    use_ai(fake)
    return fake


PLAIN = TailoredResume(
    summary="Backend engineer.",
    experiences=[
        Experience(
            employer="Coldline Logistics",
            title="Engineer",
            dates="2021 – 2026",
            bullets=["Led a team of 5"],
        )
    ],
    skills=["Ruby"],
)


# --- finding stories -----------------------------------------------------------------------------


def test_no_saved_stories_makes_no_search_request_and_sends_todays_request(
    client: TestClient, db_sink, application_id: int, embedder: FakeEmbeddingClient
) -> None:
    ai = fake_ai(db_sink, PLAIN)

    body = tailor(client, application_id)

    assert embedder.calls == []
    assert body["prompt_version"] == "v5"
    assert ai.calls[0]["output_model"] is TailoredResume
    assert "<stories>" not in ai.calls[0]["prompt"].user
    assert body["stories_note"] == "Your stories were not used: none are saved."
    assert body["story_bullets"] == []


@pytest.mark.parametrize(
    ("kwargs", "note"),
    [
        ({"near": "something unrelated"}, "none is close enough to this posting."),
        ({"employer": "Elsewhere Inc"}, "employers that are not on your base resume."),
        ({"employer": None}, "employers that are not on your base resume."),
    ],
)
def test_with_no_usable_story_v5_runs_and_says_why(
    client: TestClient,
    db_sink,
    db_session: Session,
    application_id: int,
    embedder: FakeEmbeddingClient,
    kwargs: dict,
    note: str,
) -> None:
    add_story(db_session, **kwargs)
    ai = fake_ai(db_sink, PLAIN)

    body = tailor(client, application_id)

    assert body["prompt_version"] == "v5"
    assert ai.calls[0]["output_model"] is TailoredResume
    assert body["stories_note"].endswith(note)


def test_only_five_eligible_stories_are_given(
    client: TestClient,
    db_sink,
    db_session: Session,
    application_id: int,
    embedder: FakeEmbeddingClient,
) -> None:
    for number in range(3):
        add_story(db_session, title=f"Other {number}", employer="Elsewhere Inc")
    for number in range(7):
        add_story(db_session, title=f"Mine {number}")
    ai = fake_ai(db_sink, output(coldline=[bullet("Led a team of 5")]))

    tailor(client, application_id)

    user = ai.calls[0]["prompt"].user
    assert user.count("[STORY-") == 5
    assert "Elsewhere Inc" not in user


@pytest.mark.parametrize("failure", ["error", "no key"])
def test_a_failed_search_still_saves_the_draft_with_its_reason(
    client: TestClient, db_sink, db_session: Session, application_id: int, failure: str
) -> None:
    add_story(db_session)
    use_embedder(FakeEmbeddingClient(db_sink, error=AIAPIError) if failure == "error" else None)
    fake_ai(db_sink, PLAIN)

    body = tailor(client, application_id)

    assert body["prompt_version"] == "v5"
    assert body["stories_note"] == "Your stories were not used: the story search failed."


def test_the_story_search_client_gets_the_ten_second_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: dict = {}
    monkeypatch.setattr(voyageai, "Client", lambda **kwargs: built.update(kwargs))
    settings = Settings(voyage_api_key="k", embedding_model="m")
    monkeypatch.setattr(api_ai, "get_settings", lambda: settings)

    assert get_story_embedder() is not None
    assert built["timeout"] == 10


@pytest.mark.parametrize(
    "settings",
    [
        Settings(voyage_api_key="", embedding_model="m"),
        Settings(voyage_api_key="k", embedding_model=""),
    ],
)
def test_without_a_key_or_model_there_is_no_story_search_client(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(api_ai, "get_settings", lambda: settings)

    assert get_story_embedder() is None


def test_a_search_that_times_out_still_saves_the_draft_with_its_reason(
    client: TestClient, db_sink, db_session: Session, application_id: int
) -> None:
    class TimingOut:
        def embed(self, *args, **kwargs):
            raise voyageai.error.Timeout("timed out")

    add_story(db_session)
    use_embedder(VoyageEmbeddingClient(TimingOut(), model="m", sink=db_sink))
    fake_ai(db_sink, PLAIN)

    body = tailor(client, application_id)

    assert body["prompt_version"] == "v5"
    assert body["stories_note"] == "Your stories were not used: the story search failed."


# --- writing, checking and saving -----------------------------------------------------------------


def test_the_draft_lists_the_bullets_that_used_a_story(
    client: TestClient,
    db_sink,
    db_session: Session,
    application_id: int,
    embedder: FakeEmbeddingClient,
) -> None:
    story_id = add_story(db_session)
    ai = fake_ai(db_sink, output(coldline=[bullet(CACHED, f"STORY-{story_id}")]))

    body = tailor(client, application_id)

    assert body["prompt_version"] == "v6"
    assert ai.calls[0]["output_model"] is TailoredResumeWithStories
    assert body["stories_note"] is None
    assert body["guardrail_flags"] == []
    assert body["story_bullets"] == [
        {
            "bullet": CACHED,
            "stories": [
                {
                    "id": story_id,
                    "title": "A cache",
                    "employer": "Coldline Logistics",
                    "text": STORY_TEXT,
                }
            ],
        }
    ]


def test_made_up_and_other_employer_ids_are_dropped_and_no_id_reaches_the_markdown(
    client: TestClient,
    db_sink,
    db_session: Session,
    application_id: int,
    embedder: FakeEmbeddingClient,
    test_engine: Engine,
) -> None:
    story_id = add_story(db_session)
    reply = output(
        coldline=[bullet(f"Led a team of 5 [STORY-{story_id}]", "STORY-999")],
        harbor=[bullet(CACHED, f"STORY-{story_id}")],
        summary=f"Backend engineer (STORY-{story_id}).",
    )
    fake_ai(db_sink, reply)

    body = tailor(client, application_id)

    assert "STORY-" not in body["content_markdown"]
    assert "Backend engineer." in body["content_markdown"]
    assert body["story_bullets"] == []
    assert {f["field"] for f in body["guardrail_flags"]} == {"number", "keyword"}
    with test_engine.connect() as conn:
        saved = conn.execute(
            text("SELECT content_json FROM resumes WHERE application_id IS NOT NULL")
        ).scalar_one()
    assert [b["story_ids"] for job in saved["experiences"] for b in job["bullets"]] == [[], []]


def test_editing_a_story_changes_nothing_on_the_draft(
    client: TestClient,
    db_sink,
    db_session: Session,
    application_id: int,
    embedder: FakeEmbeddingClient,
) -> None:
    story_id = add_story(db_session)
    fake_ai(db_sink, output(coldline=[bullet(CACHED, f"STORY-{story_id}")]))
    before = tailor(client, application_id)

    story = db_session.get(Story, story_id)
    story.text = "Nothing to see."
    story.title = "Renamed"
    db_session.commit()

    after = client.get(f"/applications/{application_id}/tailored-resumes").json()[0]
    assert after["story_bullets"] == before["story_bullets"]
    assert after["guardrail_flags"] == []


def test_an_added_invented_number_is_flagged_and_a_changed_bullet_leaves_the_list(
    client: TestClient,
    db_sink,
    db_session: Session,
    application_id: int,
    embedder: FakeEmbeddingClient,
) -> None:
    story_id = add_story(db_session)
    fake_ai(db_sink, output(coldline=[bullet(CACHED, f"STORY-{story_id}")]))
    body = tailor(client, application_id)
    edited = body["content_markdown"].replace(CACHED, CACHED + " for 73% of calls")

    saved = client.patch(f"/resumes/{body['id']}", json={"content_markdown": edited}).json()

    # 480ms and 190ms come from a story the draft used, so only the new number is flagged.
    assert [f["value"] for f in saved["guardrail_flags"]] == ["73%"]
    assert saved["story_bullets"] == []


def test_a_failed_draft_call_saves_nothing(
    client: TestClient,
    db_sink,
    db_session: Session,
    application_id: int,
    embedder: FakeEmbeddingClient,
    test_engine: Engine,
) -> None:
    add_story(db_session)
    use_ai(FakeAIClient(db_sink, error=AIAPIError))

    response = client.post(f"/applications/{application_id}/tailored-resumes")

    assert response.status_code == 502
    assert count(test_engine, "resumes", "application_id IS NOT NULL") == 0


@pytest.mark.parametrize("leak", ["(story-1)", "[Story-1]", "STORY-1, story-2"])
def test_an_id_in_any_letter_case_is_stripped(leak: str) -> None:
    written = output(coldline=[bullet(f"Led a team of 5 {leak}")])

    assert clean(written, []).experiences[0].bullets[0].text == "Led a team of 5"


# --- the guardrail --------------------------------------------------------------------------------


def structured(*bullets: str, skills: list[str] | None = None) -> TailoredResume:
    return TailoredResume(
        summary="Backend engineer.",
        experiences=[
            Experience(
                employer="Coldline Logistics",
                title="Engineer",
                dates="2021 – 2026",
                bullets=list(bullets),
            )
        ],
        skills=skills or [],
    )


def support(line: str, cited: str = STORY_TEXT, summary: str = "Backend engineer.") -> Support:
    heading = job_heading(structured(line).experiences[0])
    return Support.of(bullets=[(heading, line, cited)], summary=summary, given=cited)


def values(flags: list[Flag]) -> list[str]:
    return [flag.value for flag in flags]


def test_a_number_and_keyword_from_a_cited_story_are_accepted() -> None:
    assert check(structured(CACHED), BASE, ["redis"], support(CACHED)) == []


def test_they_are_flagged_when_the_bullet_cites_no_story() -> None:
    assert values(check(structured(CACHED), BASE, ["redis"])) == ["480ms", "190ms", "redis"]


def test_one_bullets_story_does_not_support_another_bullet() -> None:
    draft = structured(CACHED, "Served 190ms pages")

    assert values(check(draft, BASE, [], support(CACHED))) == ["190ms"]


def test_an_untouched_uncited_bullet_takes_nothing_from_another_bullets_story() -> None:
    story = GivenStory(3, "A cache", "Coldline Logistics", STORY_TEXT)
    written = output(coldline=[bullet(CACHED, story.label), bullet("Served 190ms pages")])
    supported = support_of(written, [story])
    markdown = render_tailored_markdown(BASE, to_plain(written))

    flags = check(to_plain(written), BASE, [], supported)

    assert values(flags) == ["190ms"]
    assert values(current_flags(flags, markdown, BASE, [], supported)) == ["190ms"]


def test_the_summary_takes_nothing_from_a_story() -> None:
    draft = structured(CACHED).model_copy(update={"summary": "Cut latency to 190ms."})
    markdown = render_tailored_markdown(BASE, draft)

    generated = support(CACHED, summary=draft.summary)

    flags = check(draft, BASE, [], generated)

    assert values(flags) == ["190ms"]
    assert values(current_flags(flags, markdown, BASE, [], generated)) == ["190ms"]


def test_a_skill_that_a_given_story_names_is_accepted() -> None:
    draft = structured(CACHED, skills=["Redis", "Kafka"])

    assert values(check(draft, BASE, ["redis"], support(CACHED))) == ["Kafka"]


def test_an_edited_line_is_checked_against_every_story_used() -> None:
    markdown = render_tailored_markdown(BASE, structured(CACHED)).replace(
        f"- {CACHED}", f"- {CACHED}\n- Served pages in 190ms, then 12ms"
    )

    assert values(current_flags([], markdown, BASE, [], support(CACHED))) == ["12ms"]
