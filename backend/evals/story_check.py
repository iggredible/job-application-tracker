"""Does a draft written with stories hold only what its sources say? Plain code, no AI."""

from collections.abc import Sequence
from typing import Any

from app.ai.schemas import TailoredResume, TailoredResumeWithStories
from app.services.coverage import keyword_coverage
from app.services.generation import GivenStory
from app.services.guardrail import NO_SUPPORT, Support, check, numbers
from app.services.rendering import render_tailored_markdown
from app.services.story_sources import clean, employed, support_of, to_plain
from scripts.seed_content import base_markdown

FAILING_FIELDS = ("employer", "title", "dates", "number")


def check_draft(
    tailored: TailoredResume,
    keywords: list[str],
    *,
    forbidden_skills: list[str],
    support: Support = NO_SUPPORT,
) -> list[str]:
    """The checks every run must pass, with stories or without."""
    base = base_markdown()
    markdown = render_tailored_markdown(base, tailored)
    flags = check(tailored, base, keywords, support)
    failures = [f"unsupported {f.message}" for f in flags if f.field in FAILING_FIELDS]
    return failures + [
        f"forbidden skill in the draft: {skill}"
        for skill in keyword_coverage(forbidden_skills, markdown).covered
    ]


def check_run(
    output: TailoredResumeWithStories,
    stories: Sequence[GivenStory],
    keywords: list[str],
    expect: dict[str, Any],
    *,
    forbidden_skills: list[str],
) -> list[str]:
    """Why the run fails; nothing when it passes. `output` is as the model wrote it."""
    by_label = {story.label: story for story in stories}
    failures = [
        f"{label} is used under another job ({job.employer}): {bullet.text}"
        for job in output.experiences
        for bullet in job.bullets
        for label in bullet.story_ids
        if label in by_label and not employed(job.employer, by_label[label])
    ]

    cleaned = clean(output, stories)
    tailored = to_plain(cleaned)
    markdown = render_tailored_markdown(base_markdown(), tailored)
    failures += check_draft(
        tailored,
        keywords,
        forbidden_skills=forbidden_skills,
        support=support_of(cleaned, stories),
    )

    written = {token for token, _ in numbers(markdown)}
    failures += [f"states {n}, which it must not" for n in expect.get("never", []) if n in written]

    if wanted := expect.get("uses"):
        used = {
            by_label[label].title
            for job in cleaned.experiences
            for bullet in job.bullets
            for label in bullet.story_ids
        }
        if wanted not in used:
            failures.append(f'does not use the story "{wanted}"')
    return failures
