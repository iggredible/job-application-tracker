"""The stories eval for tailoring. Run by hand against the real models: `make eval-stories`.

    make eval-stories        (or: cd backend && uv run python -m evals.run_stories)

For the postings in `evals/jds/` and the unrelated one in `evals/unrelated/`, it searches the
sample stories and tailors the seed base resume three times each, as the app would. Each posting
also gets its keywords from `analyze()` and one v5 draft to compare coverage with. Stories are
searched in memory and calls are logged to an in-memory sink, so it opens no database session.

It costs money and the output varies between runs, so it never runs in CI. It needs the
Anthropic and Voyage settings (see .env). Exit code: 0 all runs passed, 1 any failed, 2 not
configured.
"""

import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ai.prompts import tailor_resume_v5, tailor_resume_v6
from app.ai.sinks import InMemoryLogSink
from app.ai.types import AIClient, AIConfigurationError, AIError, LogSink
from app.services.coverage import keyword_coverage
from app.services.generation import analyze, tailor, tailor_with_stories
from app.services.rendering import render_tailored_markdown
from app.services.stories import StoryError
from app.services.story_sources import NONE_CLOSE, StorySearch, clean, to_plain
from evals import run_fact_check as facts
from evals.story_check import check_draft, check_run

EVALS_DIR = Path(__file__).resolve().parent
UNRELATED_DIR = EVALS_DIR / "unrelated"
EXPECT_FILE = EVALS_DIR / "story_expect.json"
RUNS = 3


class CountedStories(facts.InMemoryStories):
    """The methods of `StoryRepository` that the search uses, over a list."""

    def __init__(self, stories) -> None:
        super().__init__(stories)
        self._count = len(stories)

    def count(self) -> int:
        return self._count


def _coverage(keywords: list[str], markdown: str) -> float:
    return keyword_coverage(keywords, markdown).ratio


def run_posting(
    client: AIClient,
    search: StorySearch,
    posting: facts.Posting,
    expect: dict[str, Any],
) -> dict[str, Any]:
    """The analysis, the search, one v5 draft and `RUNS` drafts. A failed call fails them."""
    result: dict[str, Any] = {"name": posting.name, "v5_coverage": None, "runs": []}
    base = facts.RESUME
    try:
        keywords = analyze(client, posting_text=posting.text, application_id=None).output.keywords
        sources = search.find(posting.text, base)
        inputs = {
            "base_resume": base,
            "posting_text": posting.text,
            "keywords": keywords,
            "application_id": None,
        }
        v5 = render_tailored_markdown(base, tailor(client, **inputs).output)
    except AIError as exc:
        error = [f"{type(exc).__name__}: {exc}"]
        result["runs"] = [{"failures": error} for _ in range(RUNS)]
        return result
    result["v5_coverage"] = _coverage(keywords, v5)
    result["stories"] = [story.title for story in sources.stories]
    result["reason"] = sources.reason

    for _ in range(RUNS):
        run: dict[str, Any] = {"failures": [], "coverage": None}
        result["runs"].append(run)
        try:
            if expect.get("no_story"):
                # No story must be found, and the draft is then v5's.
                if sources.reason != NONE_CLOSE:
                    run["failures"] = [f"found stories: {result['stories']}"]
                    continue
                written = tailor(client, **inputs).output
                run["failures"] = check_draft(
                    written, keywords, forbidden_skills=posting.forbidden_skills
                )
                markdown = render_tailored_markdown(base, written)
            else:
                if not sources.stories:
                    run["failures"] = [f"no story was found ({sources.reason})"]
                    continue
                written = tailor_with_stories(client, stories=sources.stories, **inputs).output
                run["failures"] = check_run(
                    written,
                    sources.stories,
                    keywords,
                    expect,
                    forbidden_skills=posting.forbidden_skills,
                )
                markdown = render_tailored_markdown(base, to_plain(clean(written, sources.stories)))
        except AIError as exc:
            run["failures"] = [f"{type(exc).__name__}: {exc}"]
            continue
        run["coverage"] = _coverage(keywords, markdown)
        run["output"] = written.model_dump()
    return result


def format_posting(result: dict[str, Any]) -> str:
    lines = [result["name"]]
    for number, run in enumerate(result["runs"], start=1):
        status = "FAIL" if run["failures"] else "PASS"
        coverage = run.get("coverage")
        note = ""
        if coverage is not None:
            v5 = result["v5_coverage"]
            drop = " (dropped)" if coverage < v5 else ""
            note = f"  coverage {coverage:.0%}, v5 {v5:.0%}{drop}"
        lines.append(f"  run {number}: {status}{note}")
        lines += [f"    - {failure}" for failure in run["failures"]]
    return "\n".join(lines)


def main(
    *,
    make_clients: Callable[[LogSink], facts.Clients] = facts.build_clients,
    results_dir: Path = facts.RESULTS_DIR,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    sink = InMemoryLogSink()
    try:
        client, embedder = make_clients(sink)
        postings = facts.load_postings() + facts.load_postings(UNRELATED_DIR)
        expected = json.loads(EXPECT_FILE.read_text())
        stories = facts.load_sample_stories()
    except (AIConfigurationError, facts.PostingError, StoryError, OSError, ValueError) as exc:
        print(f"Cannot run the eval: {exc}")
        return 2

    try:
        texts = [facts._story_text(s) for s in stories]
        embedded = embedder.embed(texts, input_type="document")
        queries = embedder.embed([p.text for p in postings], input_type="query")
    except AIError as exc:
        print(f"Cannot embed the stories and postings: {type(exc).__name__}: {exc}")
        return 1
    for story, vector in zip(stories, embedded.vectors, strict=True):
        story.embedding = vector
    search = StorySearch(CountedStories(stories), facts.EmbeddedPostings(postings, queries))

    results = []
    for posting in postings:
        result = run_posting(client, search, posting, expected.get(posting.name, {}))
        results.append(result)
        print(format_posting(result))

    runs = [run for result in results for run in result["runs"]]
    passed = sum(not run["failures"] for run in runs)
    print(f"\n{passed} of {len(runs)} runs passed")

    model = next((r.model for r in sink.records if r.model != embedder.model), "unknown")
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"stories_{tailor_resume_v6.VERSION}_{model}.json"
    data = {
        "ran_at": now().isoformat(),
        "model": model,
        "prompt_versions": [tailor_resume_v5.VERSION, tailor_resume_v6.VERSION],
        "passed": passed,
        "total": len(runs),
        "postings": results,
    }
    path.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Results written to {path}")
    return 0 if passed == len(runs) else 1


if __name__ == "__main__":
    sys.exit(main())
