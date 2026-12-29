"""The intake eval: does the model find the posting in a messy pasted page?

    make eval-intake        (or: cd backend && uv run python -m evals.run_intake)

Each folder in `evals/pages/` holds `page.txt`, a made-up page laid out like one from a real job
site, and `expect.json`. For each page it makes the same call as the app and then checks, in plain
code, the company, the role, text that must be kept or dropped, and keywords that belong to other
things on the page. Calls are logged to an in-memory sink, so it never opens a database session.

It costs money and the model's output varies between runs, so it never runs in CI. It needs
ANTHROPIC_API_KEY and ANTHROPIC_MODEL (see .env). Exit code: 0 all pages passed, 1 any failed,
2 not configured or a bad page.
"""

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ai.prompts import posting_analysis_v2
from app.ai.sinks import InMemoryLogSink
from app.ai.types import AIClient, AIConfigurationError, AIError, LogSink
from app.services.generation import read_page
from app.services.intake import PagePosting, posting_from
from evals.run import RESULTS_DIR, build_client

PAGES_DIR = Path(__file__).resolve().parent / "pages"


class PageError(Exception):
    """A saved page is missing a file or has bad content. The message names it."""


@dataclass(frozen=True)
class Page:
    name: str
    text: str
    company: str
    role: str
    keep: list[str] = field(default_factory=list)
    drop: list[str] = field(default_factory=list)
    forbidden_keywords: list[str] = field(default_factory=list)


def load_pages(root: Path = PAGES_DIR) -> list[Page]:
    folders = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    if not folders:
        raise PageError(f"no pages in {root}")
    pages = []
    for folder in folders:
        try:
            expect = json.loads((folder / "expect.json").read_text())
            page = Page(name=folder.name, text=(folder / "page.txt").read_text(), **expect)
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            raise PageError(f"page {folder.name}: {exc}") from exc
        # A check on text that is not on the page could never fail, or never pass.
        for quote in [page.company, page.role, *page.keep, *page.drop]:
            if quote not in page.text:
                raise PageError(f"page {folder.name}: {quote!r} is not in page.txt")
        pages.append(page)
    return pages


def score(page: Page, posting: PagePosting) -> list[str]:
    """Every failure, as a line to print. Empty means the page passed."""
    failures = []
    for name, wanted, got in (
        ("company", page.company, posting.company),
        ("role", page.role, posting.role),
    ):
        if (got or "").casefold() != wanted.casefold():
            failures.append(f"{name} is {got!r}, expected {wanted!r}")
    failures += [f"lost {q!r}" for q in page.keep if q not in posting.posting_text]
    failures += [f"kept {q!r}" for q in page.drop if q in posting.posting_text]
    forbidden = {keyword.casefold() for keyword in page.forbidden_keywords}
    failures += [
        f"keyword {k!r} is not from the posting" for k in posting.keywords if k in forbidden
    ]
    return failures


def main(
    *,
    make_client: Callable[[LogSink], AIClient] = build_client,
    pages_dir: Path = PAGES_DIR,
    results_dir: Path = RESULTS_DIR,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    sink = InMemoryLogSink()
    try:
        client = make_client(sink)
        pages = load_pages(pages_dir)
    except (AIConfigurationError, PageError) as exc:
        print(f"Cannot run the eval: {exc}")
        return 2

    results: list[dict[str, Any]] = []
    for page in pages:
        posting = None
        try:
            posting = posting_from(read_page(client, page_text=page.text).output, page.text)
            failures = score(page, posting)
        except AIError as exc:
            failures = [f"{type(exc).__name__}: {exc}"]
        record = sink.records[-1]
        passed = not failures
        print(f"{'PASS' if passed else 'FAIL'}  {page.name}  ({record.latency_ms / 1000:.1f}s)")
        for failure in failures:
            print(f"    - {failure}")
        results.append(
            {
                "name": page.name,
                "passed": passed,
                "failures": failures,
                "company": posting.company if posting else None,
                "role": posting.role if posting else None,
                "keywords": posting.keywords if posting else [],
                "tokens": {"input": record.input_tokens, "output": record.output_tokens},
                "latency_ms": record.latency_ms,
                "cost": None if record.estimated_cost is None else str(record.estimated_cost),
            }
        )

    model, version = sink.records[0].model, posting_analysis_v2.VERSION
    passed_count = sum(result["passed"] for result in results)
    print(f"\n{passed_count} of {len(results)} passed ({model}, posting_analysis {version})")
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"intake_posting_analysis-{version}_{model}.json"
    data = {
        "ran_at": now().isoformat(),
        "model": model,
        "prompt_versions": {"posting_analysis": version},
        "passed": passed_count,
        "total": len(results),
        "pages": results,
    }
    path.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Results written to {path}")
    return 0 if passed_count == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
