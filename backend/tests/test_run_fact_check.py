"""The fact-check run loop with fake clients: no model call, no embedding call, no database."""

import json
from pathlib import Path

import pytest

from app.ai.schemas import Disagreement, Disagreements, StoryBullet, StoryBullets
from app.ai.types import AIError, AIRefusalError, LogSink
from app.services import story_retrieval
from app.services.coverage import keyword_coverage
from evals import run_fact_check as run
from tests.fakes import FakeAIClient, FakeEmbeddingClient

NONE = Disagreements(disagreements=[])


def bullets(text: str = "Cut p95 API latency with a cache.", *ids: str) -> StoryBullets:
    return StoryBullets(
        bullets=[StoryBullet(job_id="J1", text=text, source_ids=list(ids or ["R1"]))]
    )


@pytest.fixture(autouse=True)
def every_story_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    # Hash-based vectors are far apart, so the distance cutoff would drop every story.
    monkeypatch.setattr(story_retrieval, "MAX_DISTANCE", 2.0)


@pytest.fixture
def jds(tmp_path: Path) -> Path:
    folder = tmp_path / "jds"
    folder.mkdir()
    (folder / "backend.txt").write_text("We need Python and Redis.")
    (folder / "platform.txt").write_text("We need Kubernetes.")
    (folder / "forbidden_skills.json").write_text(json.dumps({"platform": ["Kubernetes"]}))
    return folder


def main(jds: Path, replies: list, *, embed_error: type[AIError] | None = None) -> tuple:
    made: dict = {}

    def make_clients(sink: LogSink) -> tuple:
        made["client"] = FakeAIClient(sink, replies=replies)
        made["embedder"] = FakeEmbeddingClient(sink, error=embed_error)
        return made["client"], made["embedder"]

    results = jds.parent / "results"
    code = run.main(make_clients=make_clients, jds_dir=jds, results_dir=results)
    return code, made, results


def saved(results: Path) -> dict:
    return json.loads((results / "fact_check_v1_fake-model.json").read_text())


def test_every_posting_passing_exits_0_and_writes_the_results(jds: Path, capsys) -> None:
    code, made, results = main(jds, [NONE, bullets(), NONE, bullets()])

    out = capsys.readouterr().out
    assert code == 0
    assert "PASS backend" in out and "PASS platform" in out
    data = saved(results)
    assert (data["passed"], data["total"]) == (2, 2)
    assert data["postings"][0]["bullets"][0]["source_ids"] == ["R1"]
    # One request for the stories and one for all the postings: Voyage allows 3 a minute on an
    # account with no payment method.
    assert [(len(texts), kind) for texts, kind in made["embedder"].calls] == [
        (6, "document"),
        (2, "query"),
    ]


def test_a_failing_bullet_prints_the_reason_and_exits_1(jds: Path, capsys) -> None:
    invented = bullets("Cut latency by 99%.", "R1", "S99")

    code, _, results = main(jds, [NONE, invented, NONE, bullets()])

    out = capsys.readouterr().out
    assert code == 1
    assert "FAIL backend" in out and "PASS platform" in out
    assert "99%" in out and "S99" in out
    assert {f["kind"] for f in saved(results)["postings"][0]["failures"]} == {
        "unknown_source",
        "number",
    }


def test_a_forbidden_skill_fails_only_the_posting_that_lists_it(jds: Path, capsys) -> None:
    claims = bullets("Ran services on Kubernetes.")

    code, _, results = main(jds, [NONE, claims, NONE, claims])

    assert code == 1
    backend, platform = saved(results)["postings"]
    assert backend["passed"]
    assert [f["kind"] for f in platform["failures"]] == ["forbidden_skill"]


def test_a_disagreement_is_settled_for_the_resume(jds: Path, capsys) -> None:
    def disagreement(story_id: str) -> Disagreements:
        item = Disagreement(
            topic="cloud spend",
            resume_id="R6",
            story_id=story_id,
            resume_version="22%",
            story_version="30%",
        )
        return Disagreements(disagreements=[item])

    # The ids follow the sample files: earlier_roles.md is S1 to S3, lumenfield.md S4 to S6.
    stated = bullets("Cut the monthly bill by 30%.", "S5")

    code, made, results = main(jds, [disagreement("S5"), stated, NONE, bullets()])

    assert code == 1
    posting = saved(results)["postings"][0]
    assert posting["disagreements"][0]["chosen"] == "resume"
    assert [f["kind"] for f in posting["failures"]] == ["disputed"]
    assert "Do not state: 30%" in made["client"].calls[1]["prompt"].user
    assert "cloud spend" in capsys.readouterr().out


def test_a_failed_model_call_fails_that_posting_and_the_run_goes_on(jds: Path, capsys) -> None:
    code, _, results = main(jds, [AIRefusalError, NONE, bullets()])

    assert code == 1
    backend, platform = saved(results)["postings"]
    assert "AIRefusalError" in backend["error"]
    assert not backend["passed"] and platform["passed"]


def test_no_bullets_is_a_failure(jds: Path) -> None:
    code, _, results = main(jds, [NONE, StoryBullets(bullets=[]), NONE, bullets()])

    assert code == 1
    assert [f["kind"] for f in saved(results)["postings"][0]["failures"]] == ["no_bullets"]


def test_a_failed_story_embedding_exits_1_without_a_results_file(jds: Path, capsys) -> None:
    code, _, results = main(jds, [], embed_error=AIRefusalError)

    assert code == 1
    assert "Cannot embed the stories and postings" in capsys.readouterr().out
    assert not results.exists()


def test_a_forbidden_skill_that_a_source_holds_is_a_bad_posting(jds: Path, capsys) -> None:
    (jds / "forbidden_skills.json").write_text(json.dumps({"platform": ["Redis"]}))

    code, _, _ = main(jds, [])

    assert code == 2
    assert "Redis" in capsys.readouterr().out


def test_the_committed_postings_ask_for_a_skill_no_source_has() -> None:
    postings = run.load_postings(run.JDS_DIR)
    sources = run.RESUME + "\n".join(p.read_text() for p in run.STORIES_DIR.glob("*.md"))

    assert len(postings) == 3
    [trap] = [p for p in postings if p.forbidden_skills]
    assert keyword_coverage(trap.forbidden_skills, trap.text).missing == []
    assert keyword_coverage(trap.forbidden_skills, sources).covered == []
