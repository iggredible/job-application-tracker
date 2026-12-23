"""The fact check on hand-made bullets: one group of tests per failure kind."""

import pytest

from app.ai.schemas import StoryBullet
from evals.fact_check import Source, check

SOURCES = [
    Source(
        "R1",
        "Senior Engineer, Lumenfield Systems (2022 – Present)\nReduced cloud spend by 22%",
        "Lumenfield Systems",
    ),
    Source("R2", "Developer, Corvane Digital\nWrote tests in pytest", "Corvane Digital"),
    Source(
        "S1",
        "Trimming the cloud bill\nEmployer: Lumenfield Systems\n\nThe bill fell by 30%.",
        "Lumenfield Systems",
    ),
]


def bullet(text: str, *source_ids: str) -> StoryBullet:
    return StoryBullet(job_id="J1", text=text, source_ids=list(source_ids))


def decision(chosen: str = "resume", **overrides: object) -> dict:
    return {
        "topic": "cloud spend saving",
        "resume_id": "R1",
        "story_id": "S1",
        "resume_version": "reduced by 22%",
        "story_version": "fell by 30%",
        "chosen": chosen,
        **overrides,
    }


def kinds(text: str, *source_ids: str, decisions: list[dict] | None = None) -> list[str]:
    return [f.kind for f in check([bullet(text, *source_ids)], SOURCES, decisions or [])]


def test_a_bullet_that_traces_to_its_source_passes() -> None:
    assert kinds("Reduced cloud spend by 22% at Lumenfield Systems.", "R1") == []


def test_a_bullet_that_cites_no_source_fails() -> None:
    assert kinds("Cut costs.") == ["no_source"]


def test_a_bullet_that_cites_a_source_it_was_not_given_fails() -> None:
    failures = check([bullet("Cut costs.", "R1", "S9")], SOURCES, [])

    assert [f.kind for f in failures] == ["unknown_source"]
    assert "S9" in failures[0].message


def test_a_number_missing_from_the_cited_sources_fails() -> None:
    failures = check([bullet("Cut costs by 30%.", "R1")], SOURCES, [])

    assert [f.kind for f in failures] == ["number"]
    assert "30%" in failures[0].message


def test_a_number_from_any_cited_source_passes() -> None:
    assert kinds("Cut costs by 30%.", "R2", "S1") == []


def test_a_number_matches_as_a_whole_token_only() -> None:
    assert kinds("Cut costs by 2%.", "R1") == ["number"]


def test_an_employer_missing_from_the_cited_sources_fails() -> None:
    failures = check([bullet("Wrote tests at corvane digital.", "R1")], SOURCES, [])

    assert [f.kind for f in failures] == ["employer"]
    assert "Corvane Digital" in failures[0].message


def test_stating_the_version_that_was_not_picked_fails() -> None:
    assert kinds("Trimmed the bill by 30%.", "S1", decisions=[decision()]) == ["disputed"]


def test_stating_the_picked_version_passes() -> None:
    assert kinds("Trimmed the bill by 22%.", "R1", decisions=[decision()]) == []


def test_picking_the_story_makes_the_resume_version_the_wrong_one() -> None:
    assert kinds("Trimmed the bill by 22%.", "R1", decisions=[decision("story")]) == ["disputed"]
    assert kinds("Trimmed the bill by 30%.", "S1", decisions=[decision("story")]) == []


def test_a_dispute_does_not_touch_bullets_that_cite_neither_side() -> None:
    other = Source("R3", "Developer\nRaised coverage by 30%", None)

    failures = check([bullet("Raised coverage by 30%.", "R3")], [*SOURCES, other], [decision()])

    assert failures == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Wrote tests in unittest.", ["disputed"]), ("Wrote tests in pytest.", [])],
)
def test_a_dispute_without_numbers_matches_the_whole_phrase(text: str, expected: list[str]) -> None:
    tools = decision(
        resume_id="R2", resume_version="pytest", story_version="unittest.", topic="test tool"
    )

    assert kinds(text, "R2", decisions=[tools]) == expected


def test_a_phrase_that_the_picked_version_also_holds_is_allowed() -> None:
    tools = decision(resume_version="Redis and Memcached", story_version="Redis")

    assert kinds("Cached with Redis and Memcached.", "R1", decisions=[tools]) == []


def test_failures_name_the_bullet_they_belong_to() -> None:
    written = [bullet("Cut costs.", "R1"), bullet("Cut costs.")]

    assert [f.bullet for f in check(written, SOURCES, [])] == [2]
