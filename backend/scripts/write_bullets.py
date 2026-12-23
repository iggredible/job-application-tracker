"""Write resume bullets for a job posting from the base resume and the storybank.

    make bullets JD=path/to/posting.txt

Each run embeds the posting and calls the model once or twice, which costs money. The result is
saved as a draft: approve or reject it with `make approve ID=...` or `make reject ID=...`.
"""

import argparse
import sys
from pathlib import Path

from app.ai.client import AnthropicAIClient
from app.ai.embeddings import VoyageEmbeddingClient
from app.ai.schemas import Disagreement
from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIConfigurationError, AIError
from app.core.config import get_settings
from app.core.db import get_session_factory
from app.repositories.resumes import ResumeRepository
from app.repositories.stories import StoryRepository
from app.repositories.story_bullet_drafts import StoryBulletDraftRepository
from app.services.story_bullets import (
    MIN_PER_JOB,
    RESUME,
    STORY,
    StoryBulletsError,
    StoryBulletService,
    WrittenBullets,
)
from app.services.story_retrieval import EmptyPostingError, VectorStoryRetriever


def ask(item: Disagreement, unknown: list[str]) -> str:
    """Show both versions until the user picks one. Enter picks the resume."""
    note = f" (unverified: {', '.join(unknown)} not given to the model)" if unknown else ""
    print(f"The resume and a story disagree: {item.topic}{note}")
    print(f"  Resume ({item.resume_id or 'outside its bullets'}): {item.resume_version}")
    print(f"  Story ({item.story_id}): {item.story_version}")
    while True:
        answer = input("Which should be used? [Enter = resume, s = story] ").strip().lower()
        if answer in ("", "r"):
            return RESUME
        if answer == "s":
            return STORY


def format_result(result: WrittenBullets) -> str:
    draft = result.draft
    lines: list[str] = []
    job_id = None
    for number, bullet in enumerate(draft.bullets, start=1):
        if bullet["job_id"] != job_id:
            if job_id is not None:
                lines.append("")
            job_id = bullet["job_id"]
            lines.append(bullet["job"] or "Unknown job")
        ids = ", ".join(bullet["source_ids"])
        lines.append(f"- {bullet['text']} {f'[{ids}]' if ids else '(no source)'}")
        lines.extend(f"  FLAG: {f['message']}" for f in draft.flags if f["bullet"] == number)

    cited = {source_id for bullet in draft.bullets for source_id in bullet["source_ids"]}
    stories = [(i, story) for i, story in result.stories.items() if i in cited]
    lines.append("")
    if stories:
        lines.append("Stories cited:")
        lines.extend(f"{source_id}: {story.title}" for source_id, story in stories)
    else:
        lines.append("No stories were used.")
    resume_lines = [b for b in result.sources.bullets if b.id in cited]
    if resume_lines:
        lines.extend(["", "Resume lines cited:"])
        lines.extend(f"{b.id}: {b.text}" for b in resume_lines)

    notes = []
    for job in result.sources.jobs:
        count = sum(bullet["job_id"] == job.id for bullet in draft.bullets)
        if count < MIN_PER_JOB:
            noun = "bullet" if count == 1 else "bullets"
            notes.append(f"Note: {job.heading} has only {count} {noun}.")
    if result.left_out:
        titles = ", ".join(result.left_out)
        notes.append(f"Left out, no job on your resume has their employer: {titles}")
    if notes:
        lines.extend(["", *notes])

    lines.append("")
    lines.append(
        f"Saved draft {draft.id}. Approve with `make approve ID={draft.id}` "
        f"or reject with `make reject ID={draft.id}`."
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.write_bullets", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument("posting", type=Path)
    args = parser.parse_args(argv)
    try:
        posting = args.posting.read_text(encoding="utf-8")
        settings = get_settings()
        sink = DatabaseLogSink(get_session_factory())
        # Both clients before any call, so a missing key costs nothing.
        client = AnthropicAIClient.from_settings(settings, sink)
        embedder = VoyageEmbeddingClient.from_settings(settings, sink)
        with get_session_factory()() as session:
            service = StoryBulletService(
                StoryBulletDraftRepository(session),
                ResumeRepository(session),
                VectorStoryRetriever(StoryRepository(session), embedder),
                client,
            )
            print(format_result(service.write(posting, ask)))
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. No draft was saved.", file=sys.stderr)
        return 1
    except (
        OSError,
        UnicodeDecodeError,
        AIError,
        AIConfigurationError,
        EmptyPostingError,
        StoryBulletsError,
    ) as error:
        print(f"No draft was saved: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
