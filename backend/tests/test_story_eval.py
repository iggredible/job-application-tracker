"""The stories eval: what fails a run, and a run of the whole script against fakes."""

import json
from pathlib import Path

from app.ai.embeddings import EmbeddingResult
from app.ai.schemas import (
    PostingAnalysisOutput,
    StoryExperience,
    TailoredBullet,
    TailoredResumeWithStories,
)
from app.services.generation import GivenStory
from evals import run_stories
from evals.story_check import check_run
from scripts.seed_content import base_resume
from tests.fakes import FakeAIClient, FakeEmbeddingClient, fake_vector

LATENCY = GivenStory(1, "Cutting API latency with a cache", "Lumenfield Systems", "p95 of 480ms")
BILL = GivenStory(2, "Trimming the cloud bill", "Lumenfield Systems", "The bill fell by 30%.")
STORY_AXIS = "stories"
EXPECT = {"uses": LATENCY.title, "never": ["30%"]}


def draft(line: str, *ids: str, employer: str = "Lumenfield Systems") -> TailoredResumeWithStories:
    jobs = {job.employer: job for job in base_resume().experiences}
    job = jobs[employer]
    return TailoredResumeWithStories(
        summary="Backend engineer.",
        experiences=[
            StoryExperience(
                employer=job.employer,
                title=job.title,
                dates=job.dates,
                bullets=[TailoredBullet(text=line, story_ids=list(ids))],
            )
        ],
        skills=["Python"],
    )


def failures(output: TailoredResumeWithStories, expect: dict = EXPECT) -> str:
    return "\n".join(check_run(output, [LATENCY, BILL], [], expect, forbidden_skills=[]))


def test_a_clean_draft_passes() -> None:
    assert failures(draft("Cut latency to 190ms", "STORY-1")) == ""


def test_the_checker_fails_the_planted_30_percent() -> None:
    assert "30%" in failures(draft("Cut cloud spend by 30%", "STORY-1", "STORY-2"))


def test_the_checker_fails_an_invented_number() -> None:
    assert "77%" in failures(draft("Cut latency by 77%", "STORY-1"))


def test_the_checker_fails_a_story_under_the_wrong_job() -> None:
    output = draft("Wrote tests", "STORY-1", employer="Corvane Digital")

    assert "another job" in failures(output, {})


def test_the_checker_fails_a_missing_expected_story() -> None:
    assert "does not use" in failures(draft("Cut latency to 190ms"))


def test_the_script_runs_every_posting_three_times_with_no_database(tmp_path: Path) -> None:
    sink_holder = {}

    class Analysing(FakeAIClient):
        def generate(self, *, output_model, **kwargs):
            if output_model is PostingAnalysisOutput:
                self._output = PostingAnalysisOutput(requirements=[], keywords=["python"])
            elif output_model is TailoredResumeWithStories:
                self._output = draft("Cut latency to 190ms")
            else:
                self._output = base_resume()
            return super().generate(output_model=output_model, **kwargs)

    def clients(sink):
        sink_holder["ai"] = Analysing(sink)
        return sink_holder["ai"], FakeEmbeddingClient(sink)

    code = run_stories.main(make_clients=clients, results_dir=tmp_path)

    [result] = tmp_path.glob("stories_v6_*.json")
    data = json.loads(result.read_text())
    assert code in (0, 1)
    assert len(data["postings"]) == 4
    assert all(len(p["runs"]) == 3 for p in data["postings"])


def test_the_unrelated_postings_drafts_are_checked_too(tmp_path: Path) -> None:
    job = base_resume().experiences[0]
    invented = base_resume().model_copy(
        update={"experiences": [job.model_copy(update={"bullets": ["Cut costs by 77%"]})]}
    )

    class Inventing(FakeAIClient):
        def generate(self, *, output_model, **kwargs):
            if output_model is PostingAnalysisOutput:
                self._output = PostingAnalysisOutput(requirements=[], keywords=["python"])
            elif output_model is TailoredResumeWithStories:
                self._output = draft("Cut latency to 190ms")
            else:
                self._output = invented
            return super().generate(output_model=output_model, **kwargs)

    class NothingClose(FakeEmbeddingClient):
        def embed(self, texts, *, input_type):
            result = super().embed(texts, input_type=input_type)
            if input_type == "query":
                opposite = [[-x for x in fake_vector(STORY_AXIS)] for _ in texts]
                return EmbeddingResult(opposite, result.model, result.ai_call_id)
            same = [fake_vector(STORY_AXIS) for _ in texts]
            return EmbeddingResult(same, result.model, result.ai_call_id)

    run_stories.main(
        make_clients=lambda sink: (Inventing(sink), NothingClose(sink)), results_dir=tmp_path
    )

    [result] = tmp_path.glob("stories_v6_*.json")
    postings = {p["name"]: p for p in json.loads(result.read_text())["postings"]}
    for run in postings["veterinary_receptionist"]["runs"]:
        assert any("77%" in failure for failure in run["failures"])
