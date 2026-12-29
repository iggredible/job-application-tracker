"""Run the prompt eval against the real model.

    make eval                      (or: cd backend && uv run python -m evals.run)
    make eval ARGS=--prompts=v1    (measure an older tailoring prompt; the default is v5)
    make eval ARGS=--analysis=v2   (measure the v2 analysis prompt, the one paste intake runs)

Run it by hand when a prompt or the model changes. It costs money and the model's output varies
between runs, so it never runs in CI. It needs ANTHROPIC_API_KEY and ANTHROPIC_MODEL (see .env).

For each fixture it calls `analyze()` (or `read_page()` for the v2 analysis), then `tailor()` with
no examples (retrieval is off, so runs compare), and scores the draft. Calls are logged to an
in-memory sink: this module never opens a database session. Exit code: 0 all fixtures passed,
1 any failed, 2 not configured or a bad fixture.
"""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from app.ai.client import AnthropicAIClient
from app.ai.prompts import (
    PromptModule,
    posting_analysis,
    posting_analysis_v2,
    tailor_resume,
    tailor_resume_v2,
    tailor_resume_v3,
    tailor_resume_v4,
    tailor_resume_v5,
)
from app.ai.sinks import InMemoryLogSink
from app.ai.types import AIClient, AIConfigurationError, AIError, LogSink
from app.core.config import get_settings
from app.services.generation import analyze, read_page, tailor
from app.services.intake import posting_from
from evals.fixtures import FIXTURES_DIR, Fixture, FixtureError, load_fixtures
from evals.report import FixtureRun, format_table, results_file_name, to_result_json
from evals.scoring import score_error, score_fixture

RESULTS_DIR = Path(__file__).resolve().parent / "results"

# The tailoring prompt to measure, by name. v5 is what the app runs, so it is the default. The
# analysis prompt is picked on its own, so a difference between runs has one cause.
TAILOR_PROMPTS: dict[str, PromptModule] = {
    "v1": tailor_resume,
    "v2": tailor_resume_v2,
    "v3": tailor_resume_v3,
    "v4": tailor_resume_v4,
    "v5": tailor_resume_v5,
}
# v1 runs behind the Analyze button and v2 behind paste intake.
ANALYSIS_PROMPTS: dict[str, PromptModule] = {"v1": posting_analysis, "v2": posting_analysis_v2}


def build_client(sink: LogSink) -> AIClient:
    """The real client. The key and model come from ANTHROPIC_API_KEY and ANTHROPIC_MODEL."""
    return AnthropicAIClient.from_settings(get_settings(), sink)


def read_posting(client: AIClient, text: str, analysis_prompt: PromptModule) -> tuple[str, list]:
    """(the posting text to tailor from, its keywords), as the app gets them for this prompt."""
    if analysis_prompt is posting_analysis_v2:
        posting = posting_from(read_page(client, page_text=text).output, text)
        return posting.posting_text, posting.keywords
    return text, analyze(client, posting_text=text, application_id=None).output.keywords


def run_fixture(
    client: AIClient,
    sink: InMemoryLogSink,
    fixture: Fixture,
    tailor_prompt: PromptModule = tailor_resume_v5,
    analysis_prompt: PromptModule = posting_analysis,
) -> FixtureRun:
    first_record = len(sink.records)
    try:
        posting_text, keywords = read_posting(client, fixture.posting_text, analysis_prompt)
        draft = tailor(
            client,
            base_resume=fixture.base_resume,
            posting_text=posting_text,
            keywords=keywords,
            application_id=None,
            prompt=tailor_prompt,
        )
        score = score_fixture(
            fixture.name,
            base_resume=fixture.base_resume,
            keywords=keywords,
            tailored=draft.output,
            forbidden_skills=fixture.forbidden_skills,
        )
    except AIError as exc:
        score = score_error(fixture.name, f"{type(exc).__name__}: {exc}")

    records = sink.records[first_record:]
    input_tokens = [r.input_tokens for r in records if r.input_tokens is not None]
    output_tokens = [r.output_tokens for r in records if r.output_tokens is not None]
    costs = [r.estimated_cost for r in records if r.estimated_cost is not None]
    return FixtureRun(
        score,
        input_tokens=sum(input_tokens) if input_tokens else None,
        output_tokens=sum(output_tokens) if output_tokens else None,
        cost=sum(costs, Decimal(0)) if costs else None,
    )


def main(
    *,
    make_client: Callable[[LogSink], AIClient] = build_client,
    fixtures_dir: Path = FIXTURES_DIR,
    results_dir: Path = RESULTS_DIR,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    prompts: str = "v5",
    analysis: str = "v1",
) -> int:
    tailor_prompt = TAILOR_PROMPTS.get(prompts)
    if tailor_prompt is None:
        choices = ", ".join(TAILOR_PROMPTS)
        print(f"Cannot run the eval: unknown --prompts {prompts!r} (use {choices})")
        return 2
    analysis_prompt = ANALYSIS_PROMPTS.get(analysis)
    if analysis_prompt is None:
        choices = ", ".join(ANALYSIS_PROMPTS)
        print(f"Cannot run the eval: unknown --analysis {analysis!r} (use {choices})")
        return 2
    sink = InMemoryLogSink()
    try:
        client = make_client(sink)
        fixtures = load_fixtures(fixtures_dir)
    except (AIConfigurationError, FixtureError) as exc:
        print(f"Cannot run the eval: {exc}")
        return 2

    runs = [
        run_fixture(client, sink, fixture, tailor_prompt, analysis_prompt) for fixture in fixtures
    ]

    model = sink.records[0].model
    analysis_version, tailor_version = analysis_prompt.VERSION, tailor_prompt.VERSION
    versions = {"posting_analysis": analysis_version, "tailor_resume": tailor_version}
    print(f"Model: {model}")
    print(f"Prompts: posting_analysis {analysis_version}, tailor_resume {tailor_version}\n")
    print(format_table([run.score for run in runs]))

    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / results_file_name(analysis_version, tailor_version, model)
    data = to_result_json(runs, model=model, versions=versions, ran_at=now())
    path.write_text(json.dumps(data, indent=2) + "\n")
    print(f"\nResults written to {path}")

    return 0 if all(run.score.passed for run in runs) else 1


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="evals.run", description="Run the prompt eval.")
    parser.add_argument(
        "--prompts",
        default="v5",
        help="tailoring prompt to measure: v5 (what the app runs, the default), v1 to v4",
    )
    parser.add_argument(
        "--analysis",
        default="v1",
        help="analysis prompt version to measure: v1 (the Analyze button, the default) or v2 "
        "(paste intake)",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args(sys.argv[1:])
    sys.exit(main(prompts=args.prompts, analysis=args.analysis))
