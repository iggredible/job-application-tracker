"""Print the storybank stories that best match a job posting.

    make match JD=path/to/posting.txt

Each run embeds the posting once and saves nothing but the log of that call.
"""

import argparse
import sys
from pathlib import Path

from app.ai.embeddings import VoyageEmbeddingClient
from app.ai.sinks import DatabaseLogSink
from app.ai.types import AIConfigurationError, AIError
from app.core.config import get_settings
from app.core.db import get_session_factory
from app.repositories.stories import StoryRepository
from app.services.story_retrieval import EmptyPostingError, VectorStoryRetriever


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.match_stories", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument("posting", type=Path)
    args = parser.parse_args(argv)
    try:
        posting = args.posting.read_text(encoding="utf-8")
        embedder = VoyageEmbeddingClient.from_settings(
            get_settings(), DatabaseLogSink(get_session_factory())
        )
        with get_session_factory()() as session:
            retriever = VectorStoryRetriever(StoryRepository(session), embedder)
            matches = retriever.find(posting)
    except (OSError, UnicodeDecodeError, AIError, AIConfigurationError, EmptyPostingError) as error:
        print(f"No match: {error}", file=sys.stderr)
        return 1
    if not matches:
        print("No matching stories.")
    for rank, match in enumerate(matches, start=1):
        employer = match.story.employer or "-"
        print(f"{rank}. {match.story.title} | {employer} | {match.distance:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
