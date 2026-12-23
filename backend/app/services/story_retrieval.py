"""Find the storybank stories that best match a job posting.

Callers depend on `StoryRetriever`, so another kind of search can replace the vector one.
"""

from dataclasses import dataclass
from typing import Protocol

from app.ai.embeddings import EmbeddingClient
from app.models import Story
from app.repositories.stories import StoryRepository

DEFAULT_LIMIT = 5
# A story farther than this from the posting is not a match. Measured with voyage-4 on made-up
# postings: unrelated ones came no closer than 0.68, and longer related ones reached 0.65. It is
# loose on purpose, and needs checking again if the embedding model changes.
MAX_DISTANCE = 0.65


class EmptyPostingError(Exception):
    """The posting has no text. The message is for the user."""


@dataclass(frozen=True)
class RetrievedStory:
    story: Story
    distance: float  # cosine distance: smaller is closer


class StoryRetriever(Protocol):
    def find(self, posting: str, limit: int = DEFAULT_LIMIT) -> list[RetrievedStory]:
        """The closest stories within `MAX_DISTANCE`, nearest first. Empty if none are."""
        ...


class VectorStoryRetriever:
    def __init__(self, repo: StoryRepository, embedding_client: EmbeddingClient) -> None:
        self._repo = repo
        self._embedding_client = embedding_client

    def find(self, posting: str, limit: int = DEFAULT_LIMIT) -> list[RetrievedStory]:
        if not posting.strip():
            raise EmptyPostingError("The job posting is empty.")
        result = self._embedding_client.embed([posting], input_type="query")
        return [
            RetrievedStory(story, distance)
            for story, distance in self._repo.nearest(result.vectors[0], limit)
            if distance <= MAX_DISTANCE
        ]
