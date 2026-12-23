"""`make bullets`, `make approve` and `make reject`, with the fake clients."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.embeddings import EmbeddingResult, InputType
from app.ai.schemas import Disagreement, Disagreements, StoryBullet, StoryBullets
from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIAPIError, AIConfigurationError
from app.core.config import EMBEDDING_DIMENSIONS
from app.models import AICall, AIFeature, Resume, ReviewStatus, Story, StoryBulletDraft
from scripts import review_bullets, write_bullets
from tests.fakes import FakeAIClient, FakeEmbeddingClient

RESUME = """\
## Experience
### Engineer — Acme (2021 — Present)
- Built the billing API
- Cut query time from 12s to 2s

### Developer — Beta (2018 — 2021)
- Wrote import scripts
- Mentored two developers
"""


def vector(x: float, y: float) -> list[float]:
    return [x, y] + [0.0] * (EMBEDDING_DIMENSIONS - 2)


class PostingEmbeddingClient(FakeEmbeddingClient):
    """Logs like the fake, and gives every posting the same known vector."""

    def embed(self, texts: list[str], *, input_type: InputType) -> EmbeddingResult:
        result = super().embed(texts, input_type=input_type)
        return EmbeddingResult([vector(1, 0)], result.model, result.ai_call_id)


def bullet(job: str, *sources: str, text: str = "Did it.") -> StoryBullet:
    return StoryBullet(job_id=job, text=text, source_ids=list(sources))


def usual() -> StoryBullets:
    return StoryBullets(
        bullets=[
            bullet("J1", "R1", "S1", text="Built billing."),
            bullet("J1", "R2", text="Cut queries."),
            bullet("J2", "R3", text="Wrote imports."),
            bullet("J2", "R4", text="Mentored."),
        ]
    )


def disagreement(resume_id: str | None = "R2", story_id: str = "S1") -> Disagreement:
    return Disagreement(
        topic="query time",
        resume_id=resume_id,
        story_id=story_id,
        resume_version="12s to 2s",
        story_version="20s to 2s",
    )


def add_resume(session: Session, markdown: str = RESUME) -> None:
    session.add(Resume(content_markdown=markdown, status=ReviewStatus.APPROVED))
    session.commit()


def add_story(
    session: Session, title: str, employer: str | None = "Acme", closeness: float = 0.0
) -> None:
    session.add(
        Story(
            title=title,
            employer=employer,
            text=f"{title} text.",
            content_hash=title,
            embedding=vector(1, closeness),
        )
    )
    session.commit()


def drafts(session: Session) -> list[StoryBulletDraft]:
    session.expire_all()
    return list(session.scalars(select(StoryBulletDraft).order_by(StoryBulletDraft.id)))


def calls(session: Session) -> list[AICall]:
    return list(session.scalars(select(AICall).order_by(AICall.id)))


class World:
    """The command against the test database, with no call to a provider."""

    def __init__(self, monkeypatch, test_engine, db_sink: DatabaseLogSink, tmp_path) -> None:
        self.monkeypatch = monkeypatch
        self.sink = db_sink
        self.posting = tmp_path / "posting.txt"
        self.posting.write_text("Billing engineer")
        self.questions: list[str] = []
        factory = sessionmaker(test_engine)
        for module in (write_bullets, review_bullets):
            monkeypatch.setattr(module, "get_session_factory", lambda: factory)
        self.ai = FakeAIClient(db_sink, replies=[])
        self.embedder = PostingEmbeddingClient(db_sink)
        monkeypatch.setattr(
            write_bullets.AnthropicAIClient, "from_settings", lambda settings, sink: self.ai
        )
        monkeypatch.setattr(
            write_bullets.VoyageEmbeddingClient,
            "from_settings",
            lambda settings, sink: self.embedder,
        )

    def run(self, *replies, answers: tuple[str, ...] = ()) -> int:
        self.ai = FakeAIClient(self.sink, replies=list(replies))
        remaining = list(answers)

        def answer(prompt: str = "") -> str:
            self.questions.append(prompt)
            if not remaining:
                raise EOFError
            return remaining.pop(0)

        self.monkeypatch.setattr("builtins.input", answer)
        return write_bullets.main([str(self.posting)])


@pytest.fixture
def world(monkeypatch, test_engine, db_sink, tmp_path) -> World:
    return World(monkeypatch, test_engine, db_sink, tmp_path)


def test_bullets_are_printed_with_their_sources_and_saved_as_a_draft(
    db_session, world, capsys
) -> None:
    add_resume(db_session)
    add_story(db_session, "Billing rewrite")

    assert world.run(Disagreements(disagreements=[]), usual()) == 0

    assert capsys.readouterr().out == (
        "Engineer — Acme (2021 — Present)\n"
        "- Built billing. [R1, S1]\n"
        "- Cut queries. [R2]\n"
        "\n"
        "Developer — Beta (2018 — 2021)\n"
        "- Wrote imports. [R3]\n"
        "- Mentored. [R4]\n"
        "\n"
        "Stories cited:\n"
        "S1: Billing rewrite\n"
        "\n"
        "Resume lines cited:\n"
        "R1: Built the billing API\n"
        "R2: Cut query time from 12s to 2s\n"
        "R3: Wrote import scripts\n"
        "R4: Mentored two developers\n"
        "\n"
        "Saved draft 1. Approve with `make approve ID=1` or reject with `make reject ID=1`.\n"
    )
    (draft,) = drafts(db_session)
    assert draft.posting == "Billing engineer"
    assert draft.status is ReviewStatus.DRAFT and draft.reviewed_at is None
    assert draft.flags == [] and draft.decisions == []
    assert draft.bullets[0] == {
        "job_id": "J1",
        "job": "Engineer — Acme (2021 — Present)",
        "text": "Built billing.",
        "source_ids": ["R1", "S1"],
    }
    embed, compare, write = calls(db_session)
    assert [c.feature for c in (embed, compare, write)] == [
        AIFeature.EMBEDDING,
        AIFeature.STORY_DISAGREEMENTS,
        AIFeature.STORY_BULLETS,
    ]
    assert compare.retrieved_example_ids == write.retrieved_example_ids == [1]
    assert draft.ai_call_id == write.id
    sent = write.request_json["messages"][0]["content"]
    assert "[S1] Billing rewrite" in sent and "[R1] Built the billing API" in sent


def test_an_invented_or_misplaced_source_is_dropped_and_flagged(db_session, world, capsys) -> None:
    add_resume(db_session)
    add_story(db_session, "Billing rewrite")
    output = StoryBullets(
        bullets=[
            bullet("J1", "R1", "S99"),
            bullet("J1", "R3"),  # a Beta line under the Acme job
            bullet("J2", "R3", "S1"),  # an Acme story under the Beta job
            bullet("J2"),
            bullet("J7", "R4"),
        ]
    )

    assert world.run(Disagreements(disagreements=[]), output) == 0

    (draft,) = drafts(db_session)
    assert [b["source_ids"] for b in draft.bullets] == [["R1"], [], ["R3"], [], ["R4"]]
    assert [(f["bullet"], f["source_id"], f["message"]) for f in draft.flags] == [
        (1, "S99", "S99 was not given to the model"),
        (2, "R3", "R3 belongs to another job"),
        (2, None, "cites no source"),
        (3, "S1", "S1 belongs to another job"),
        (4, None, "cites no source"),
        (5, None, "J7 is not a job on your resume"),
    ]
    out = capsys.readouterr().out
    assert "- Did it. [R1]\n  FLAG: S99 was not given to the model\n" in out
    assert "- Did it. (no source)\n  FLAG: R3 belongs to another job\n" in out
    assert "Unknown job\n- Did it. [R4]\n" in out


@pytest.mark.parametrize(
    ("answers", "chosen", "kept", "dropped"),
    [
        (("",), "resume", "12s to 2s", "20s to 2s"),
        (("s",), "story", "20s to 2s", "12s to 2s"),
        (("x", "S"), "story", "20s to 2s", "12s to 2s"),
    ],
)
def test_a_disagreement_is_asked_and_the_answer_reaches_the_writer(
    db_session, world, capsys, answers, chosen, kept, dropped
) -> None:
    add_resume(db_session)
    add_story(db_session, "Billing rewrite")

    found = Disagreements(disagreements=[disagreement()])
    assert world.run(found, usual(), answers=answers) == 0

    out = capsys.readouterr().out
    assert "Resume (R2): 12s to 2s" in out and "Story (S1): 20s to 2s" in out
    assert "unverified" not in out
    assert len(world.questions) == len(answers)
    (draft,) = drafts(db_session)
    assert draft.decisions == [{**disagreement().model_dump(), "chosen": chosen, "verified": True}]
    sent = world.ai.calls[-1]["prompt"].user
    assert f"Use: {kept}" in sent and f"Do not state: {dropped}" in sent


def test_a_disagreement_with_an_unknown_id_is_shown_as_unverified(
    db_session, world, capsys
) -> None:
    add_resume(db_session)
    add_story(db_session, "Billing rewrite")

    found = Disagreements(disagreements=[disagreement("R9", "S9")])
    assert world.run(found, usual(), answers=("",)) == 0

    assert "query time (unverified: R9, S9 not given to the model)" in capsys.readouterr().out
    assert drafts(db_session)[0].decisions[0]["verified"] is False


def test_an_empty_storybank_writes_from_the_resume_only(db_session, world, capsys) -> None:
    add_resume(db_session)
    output = StoryBullets(bullets=[bullet("J1", "R1"), bullet("J1", "R2")])

    assert world.run(output) == 0

    out = capsys.readouterr().out
    assert "No stories were used." in out and "Stories cited" not in out
    assert "Note: Developer — Beta (2018 — 2021) has only 0 bullets." in out
    assert [c["feature"] for c in world.ai.calls] == [AIFeature.STORY_BULLETS]


def test_a_story_with_no_matching_employer_is_left_out_and_named(db_session, world, capsys) -> None:
    add_resume(db_session)
    add_story(db_session, "Side project", employer=None)
    add_story(db_session, "Elsewhere", employer="Gamma")

    assert world.run(usual()) == 0

    out = capsys.readouterr().out
    assert "Left out, no job on your resume has their employer: Side project, Elsewhere" in out
    assert "No stories were used." in out
    assert [c["feature"] for c in world.ai.calls] == [AIFeature.STORY_BULLETS]
    assert "Side project" not in world.ai.calls[0]["prompt"].user
    assert calls(db_session)[-1].retrieved_example_ids == [1, 2]


def test_a_job_keeps_the_six_bullets_with_the_closest_stories(db_session, world) -> None:
    add_resume(db_session)
    add_story(db_session, "Farther", closeness=0.5)  # S1
    add_story(db_session, "Closer")  # S2
    output = StoryBullets(
        bullets=[bullet("J1", "R1", text=f"resume {n}") for n in range(5)]
        + [bullet("J1", "S1", text="farther"), bullet("J1", "S2", text="closer")]
    )

    assert world.run(Disagreements(disagreements=[]), output) == 0

    assert [b["text"] for b in drafts(db_session)[0].bullets] == [
        "resume 0",
        "resume 1",
        "resume 2",
        "resume 3",
        "farther",
        "closer",
    ]


@pytest.mark.parametrize(
    ("first", "second", "kept"),
    [(6, 6, (6, 4)), (6, 3, (6, 3)), (3, 2, (3, 2))],
)
def test_two_jobs_get_at_most_ten_bullets(db_session, world, first, second, kept) -> None:
    add_resume(db_session)
    output = StoryBullets(
        bullets=[bullet("J1", "R1") for _ in range(first)]
        + [bullet("J2", "R3") for _ in range(second)]
    )

    assert world.run(output) == 0

    jobs = [b["job_id"] for b in drafts(db_session)[0].bullets]
    assert (jobs.count("J1"), jobs.count("J2")) == kept


def test_the_total_cut_never_takes_a_job_below_two(db_session, world) -> None:
    add_resume(db_session, "".join(f"## Job {n}\n- Line {n}\n" for n in range(1, 7)))
    output = StoryBullets(bullets=[bullet(f"J{n}", f"R{n}") for n in range(1, 7) for _ in range(3)])

    assert world.run(output) == 0

    jobs = [b["job_id"] for b in drafts(db_session)[0].bullets]
    assert [jobs.count(f"J{n}") for n in range(1, 7)] == [2] * 6


@pytest.mark.parametrize("posting", ["", " \n\t"])
def test_an_empty_posting_is_refused_before_any_call(db_session, world, capsys, posting) -> None:
    add_resume(db_session)
    world.posting.write_text(posting)

    assert world.run() == 1

    assert "The job posting is empty." in capsys.readouterr().err
    assert calls(db_session) == [] and drafts(db_session) == []


@pytest.mark.parametrize(
    "markdown", [None, "## Summary\nNo bullets.\n"], ids=["none", "no bullets"]
)
def test_no_usable_base_resume_is_refused_before_any_call(
    db_session, world, capsys, markdown
) -> None:
    if markdown:
        add_resume(db_session, markdown)

    assert world.run() == 1

    assert "base resume" in capsys.readouterr().err
    assert calls(db_session) == []


@pytest.mark.parametrize("failing", ["embedding", "disagreements", "bullets"])
def test_a_failed_call_saves_nothing_and_a_rerun_works(db_session, world, capsys, failing) -> None:
    add_resume(db_session)
    add_story(db_session, "Billing rewrite")
    replies = [Disagreements(disagreements=[]), usual()]
    if failing == "embedding":
        world.embedder.error = AIAPIError
    else:
        replies[0 if failing == "disagreements" else 1] = AIAPIError

    assert world.run(*replies) == 1

    assert "fake failure" in capsys.readouterr().err
    assert drafts(db_session) == []
    world.embedder.error = None
    assert world.run(Disagreements(disagreements=[]), usual()) == 0
    assert len(drafts(db_session)) == 1


def test_stopping_at_a_question_saves_nothing(db_session, world, capsys) -> None:
    add_resume(db_session)
    add_story(db_session, "Billing rewrite")

    assert world.run(Disagreements(disagreements=[disagreement()]), answers=()) == 1

    assert "Stopped" in capsys.readouterr().err
    assert drafts(db_session) == []


def test_a_missing_key_stops_before_any_call(db_session, world, capsys, monkeypatch) -> None:
    add_resume(db_session)

    def no_key(settings, sink):
        raise AIConfigurationError("ANTHROPIC_API_KEY is not set")

    monkeypatch.setattr(write_bullets.AnthropicAIClient, "from_settings", no_key)

    assert world.run() == 1

    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
    assert calls(db_session) == []


@pytest.mark.parametrize(
    ("command", "status"),
    [("approve", ReviewStatus.APPROVED), ("reject", ReviewStatus.REJECTED)],
)
def test_only_the_user_decides_a_draft_and_only_once(
    db_session, world, capsys, command, status
) -> None:
    add_resume(db_session)
    world.run(usual())
    capsys.readouterr()

    assert review_bullets.main([command, "1"]) == 0

    (draft,) = drafts(db_session)
    assert draft.status is status and draft.reviewed_at is not None
    assert capsys.readouterr().out == f"Draft 1 is {status.value}.\n"
    assert review_bullets.main(["approve", "1"]) == 1
    assert "cannot go from" in capsys.readouterr().err


def test_deciding_an_unknown_draft_fails(world, capsys) -> None:
    assert review_bullets.main(["approve", "41"]) == 1

    assert "No draft 41" in capsys.readouterr().err
