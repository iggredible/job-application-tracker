"""Load storybank stories from every .md file in a folder.

    make stories DIR=backend/stories/sample

Each `## ` heading is one story; an optional `Employer:` line names the employer. Only new
stories are inserted and embedded. A story already stored is never updated from here: edit it
on the Stories page.
"""

import argparse
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient, VoyageEmbeddingClient
from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIConfigurationError, AIError
from app.core.config import get_settings
from app.core.db import get_session_factory
from app.repositories.stories import StoryRepository
from app.services.stories import LoadReport, ParsedStory, StoryError, StoryService, parse_stories


def read_folder(folder: Path) -> list[ParsedStory]:
    files = sorted(folder.glob("*.md"))
    if not files:
        raise StoryError(f"No .md files in {folder}")
    return [story for file in files for story in parse_stories(file.read_text(encoding="utf-8"))]


def load(session: Session, folder: Path, embedder: EmbeddingClient) -> LoadReport:
    return StoryService(StoryRepository(session)).load(read_folder(folder), embedder)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.load_stories", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    try:
        embedder = VoyageEmbeddingClient.from_settings(
            get_settings(), DatabaseLogSink(get_session_factory())
        )
        with get_session_factory()() as session:
            report = load(session, args.folder, embedder)
    except (AIError, AIConfigurationError, StoryError) as error:
        print(f"Nothing was saved: {error}", file=sys.stderr)
        return 1
    print(f"Inserted {len(report.inserted)}, unchanged {len(report.unchanged)}.")
    for label in report.differing:
        print(f"Not updated, differs from the saved story: {label}. Edit it on the Stories page.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
