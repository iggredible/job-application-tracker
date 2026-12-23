"""The fact-check eval for resume bullets. Run by hand against the real models: `make eval-facts`.

    make eval-facts        (or: cd backend && uv run python -m evals.run_fact_check)

For each posting in `evals/jds/` it retrieves from the sample stories, writes bullets from them
and the seed base resume, and checks that every bullet traces to its sources. It asks no
questions: a disagreement goes to the resume. Stories are searched in memory and calls are logged
to an in-memory sink, so it never opens a database session and never reads your own stories.

It costs money and the model's output varies between runs, so it never runs in CI. It needs the
Anthropic and Voyage settings (see .env). Exit code: 0 all postings passed, 1 any failed,
2 not configured or a bad posting.
"""

import json
import math
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.ai.client import AnthropicAIClient
from app.ai.embeddings import (
    EmbeddingClient,
    EmbeddingResult,
    InputType,
    VoyageEmbeddingClient,
)
from app.ai.prompts import story_bullets, story_disagreements
from app.ai.schemas import StoryBullet
from app.ai.sinks import InMemoryLogSink
from app.ai.types import AIClient, AIConfigurationError, AIError, LogSink
from app.core.config import get_settings
from app.models import AIFeature, Story
from app.services.coverage import keyword_coverage
from app.services.generation import find_disagreements, write_bullets
from app.services.resume_sources import ResumeSources, number_resume
from app.services.stories import StoryError, embedding_input
from app.services.story_bullets import RESUME as PICK_RESUME
from app.services.story_bullets import eligible_stories, settle, versions
from app.services.story_retrieval import StoryRetriever, VectorStoryRetriever
from evals.fact_check import Failure, Source, check
from scripts.load_stories import read_folder
from scripts.seed_content import BASE_EXPERIENCES, base_markdown

EVALS_DIR = Path(__file__).resolve().parent
JDS_DIR = EVALS_DIR / "jds"
RESULTS_DIR = EVALS_DIR / "results"
STORIES_DIR = EVALS_DIR.parent / "stories" / "sample"
FORBIDDEN_FILE = "forbidden_skills.json"
RESUME = base_markdown()

Clients = tuple[AIClient, EmbeddingClient]


class PostingError(Exception):
    """A saved posting or its forbidden skills are bad. The message names it."""


@dataclass(frozen=True)
class Posting:
    name: str
    text: str
    forbidden_skills: list[str]  # skills it asks for that no source has


class InMemoryStories:
    """The one method of `StoryRepository` that retrieval uses, over a list."""

    def __init__(self, stories: Sequence[Story]) -> None:
        self._stories = stories

    def nearest(self, vector: list[float], limit: int) -> list[tuple[Story, float]]:
        ranked = [(story, _cosine_distance(vector, story.embedding)) for story in self._stories]
        return sorted(ranked, key=lambda pair: (pair[1], pair[0].id))[:limit]


class EmbeddedPostings:
    """The `EmbeddingClient` that retrieval calls, answering from one request made up front."""

    def __init__(self, postings: Sequence[Posting], result: EmbeddingResult) -> None:
        self._results = {
            posting.text: EmbeddingResult([vector], result.model, result.ai_call_id)
            for posting, vector in zip(postings, result.vectors, strict=True)
        }

    def embed(self, texts: list[str], *, input_type: InputType) -> EmbeddingResult:
        [text] = texts
        return self._results[text]


def _cosine_distance(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return 1 - dot / (math.hypot(*a) * math.hypot(*b))


def build_clients(sink: LogSink) -> Clients:
    """The real clients, both built before any call, so a missing key costs nothing."""
    settings = get_settings()
    return (
        AnthropicAIClient.from_settings(settings, sink),
        VoyageEmbeddingClient.from_settings(settings, sink),
    )


def load_postings(folder: Path = JDS_DIR) -> list[Posting]:
    paths = sorted(folder.glob("*.txt"))
    if not paths:
        raise PostingError(f"no postings in {folder}")
    listed = folder / FORBIDDEN_FILE
    try:
        forbidden = json.loads(listed.read_text()) if listed.is_file() else {}
    except json.JSONDecodeError as exc:
        raise PostingError(f"{FORBIDDEN_FILE} is not valid JSON ({exc})") from exc
    unknown = set(forbidden) - {path.stem for path in paths}
    if unknown:
        raise PostingError(f"{FORBIDDEN_FILE} names no posting: {', '.join(sorted(unknown))}")
    return [Posting(p.stem, p.read_text(), forbidden.get(p.stem, [])) for p in paths]


def load_sample_stories() -> list[Story]:
    """The sample stories, numbered from 1 in file order, without embeddings."""
    return [
        Story(id=number, title=p.title, employer=p.employer, text=p.text)
        for number, p in enumerate(read_folder(STORIES_DIR), start=1)
    ]


def _reject_covered_skills(postings: Sequence[Posting], stories: Sequence[Story]) -> None:
    """An honest bullet would fail on a forbidden skill that a source does have."""
    sources = "\n".join([RESUME, *(_story_text(story) for story in stories)])
    for posting in postings:
        covered = keyword_coverage(posting.forbidden_skills, sources).covered
        if covered:
            raise PostingError(
                f"{posting.name}: forbidden skill(s) {', '.join(covered)} are in a source"
            )


def _story_text(story: Story) -> str:
    return embedding_input(story.title, story.employer, story.text)


def build_sources(resume: ResumeSources, stories: Sequence[Story]) -> list[Source]:
    """What the model is given, by id. A resume line's text includes its heading."""
    employers = [job.employer for job in BASE_EXPERIENCES]
    jobs = {job.id: job for job in resume.jobs}
    by_job = {i: next((e for e in employers if job.employs(e)), None) for i, job in jobs.items()}
    return [
        *(Source(b.id, f"{b.heading}\n{b.text}", by_job.get(b.job_id)) for b in resume.bullets),
        *(Source(f"S{s.id}", _story_text(s), s.employer) for s in stories),
    ]


def run_posting(
    client: AIClient, retriever: StoryRetriever, resume: ResumeSources, posting: Posting
) -> dict[str, Any]:
    """One posting from retrieval to the check. A failed call is a failed posting."""
    result: dict[str, Any] = {
        "name": posting.name,
        "retrieved": [],
        "disagreements": [],
        "bullets": [],
        "failures": [],
        "error": None,
    }
    try:
        retrieved = retriever.find(posting.text)
        result["retrieved"] = [
            {"id": f"S{r.story.id}", "title": r.story.title, "distance": round(r.distance, 4)}
            for r in retrieved
        ]
        stories = [r.story for r in eligible_stories(retrieved, resume)]
        retrieved_ids = [r.story.id for r in retrieved]
        decisions: list[dict] = []
        if stories:
            found = find_disagreements(
                client, resume=resume.numbered, stories=stories, retrieved_ids=retrieved_ids
            ).output.disagreements
            decisions = settle(found, resume, stories, lambda item, unknown: PICK_RESUME)
        result["disagreements"] = decisions
        # The bullets as the model wrote them: the app drops unknown ids before showing them.
        written = write_bullets(
            client,
            posting_text=posting.text,
            resume=resume.numbered,
            stories=stories,
            decisions=[versions(d) for d in decisions],
            retrieved_ids=retrieved_ids,
        ).output.bullets
    except AIError as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    else:
        result["bullets"] = [b.model_dump() for b in written]
        failures = check(written, build_sources(resume, stories), decisions)
        failures += _forbidden(written, posting.forbidden_skills)
        if not written:
            failures.append(Failure(0, "no_bullets", "no bullets were written"))
        result["failures"] = [vars(f) for f in sorted(failures, key=lambda f: f.bullet)]
    result["passed"] = not result["failures"] and result["error"] is None
    return result


def _forbidden(written: Sequence[StoryBullet], skills: list[str]) -> list[Failure]:
    return [
        Failure(position, "forbidden_skill", f'claims "{skill}", which no source has')
        for position, bullet in enumerate(written, start=1)
        for skill in keyword_coverage(skills, bullet.text).covered
    ]


def format_posting(result: dict[str, Any]) -> str:
    lines = [f"{'PASS' if result['passed'] else 'FAIL'} {result['name']}"]
    if result["error"]:
        lines.append(f"    - {result['error']}")
    for failure in result["failures"]:
        number = failure["bullet"]
        where = f"bullet {number}: " if number else ""
        lines.append(f"    - {where}{failure['message']}")
        if number:
            lines.append(f"      {result['bullets'][number - 1]['text']}")
    for decision in result["disagreements"]:
        topic, use, avoid = versions(decision)
        lines.append(f'    note: {topic}: used "{use}", not "{avoid}"')
    return "\n".join(lines)


def _with_usage(result: dict[str, Any], records: Sequence) -> dict[str, Any]:
    """Model calls only: embeddings have no price and their tokens are not comparable."""
    calls = [r for r in records if r.feature != AIFeature.EMBEDDING]
    totals = {}
    for key in ("input_tokens", "output_tokens", "estimated_cost"):
        values = [getattr(r, key) for r in calls if getattr(r, key) is not None]
        totals[key] = sum(values) if values else None
    cost = totals["estimated_cost"]
    return {
        **result,
        "tokens": {"input": totals["input_tokens"], "output": totals["output_tokens"]},
        "cost": str(Decimal(cost)) if cost is not None else None,
    }


def main(
    *,
    make_clients: Callable[[LogSink], Clients] = build_clients,
    jds_dir: Path = JDS_DIR,
    results_dir: Path = RESULTS_DIR,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    sink = InMemoryLogSink()
    try:
        client, embedder = make_clients(sink)
        postings = load_postings(jds_dir)
        stories = load_sample_stories()
        _reject_covered_skills(postings, stories)
    except (AIConfigurationError, PostingError, StoryError, OSError) as exc:
        print(f"Cannot run the eval: {exc}")
        return 2

    try:
        embedded = embedder.embed([_story_text(s) for s in stories], input_type="document")
        queries = embedder.embed([p.text for p in postings], input_type="query")
    except AIError as exc:
        print(f"Cannot embed the stories and postings: {type(exc).__name__}: {exc}")
        return 1
    for story, vector in zip(stories, embedded.vectors, strict=True):
        story.embedding = vector
    retriever = VectorStoryRetriever(InMemoryStories(stories), EmbeddedPostings(postings, queries))
    resume = number_resume(RESUME)

    results = []
    for posting in postings:
        first = len(sink.records)
        result = run_posting(client, retriever, resume, posting)
        results.append(_with_usage(result, sink.records[first:]))
        print(format_posting(result))

    passed = sum(result["passed"] for result in results)
    print(f"\n{passed} of {len(results)} passed")

    model = next(r.model for r in sink.records if r.feature != AIFeature.EMBEDDING)
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"fact_check_{story_bullets.VERSION}_{model}.json"
    data = {
        "ran_at": now().isoformat(),
        "model": model,
        "prompt_versions": {
            "story_bullets": story_bullets.VERSION,
            "story_disagreements": story_disagreements.VERSION,
        },
        "passed": passed,
        "total": len(results),
        "postings": results,
    }
    path.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Results written to {path}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
