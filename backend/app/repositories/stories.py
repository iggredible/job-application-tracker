from collections.abc import Collection

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Story


class StoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, story_id: int) -> Story | None:
        return self._session.get(Story, story_id)

    def add(self, story: Story) -> Story:
        """Insert the row and flush so its id is available. The caller commits."""
        self._session.add(story)
        self._session.flush()
        return story

    def get_many(self, story_ids: Collection[int]) -> dict[int, Story]:
        if not story_ids:
            return {}
        query = select(Story).where(Story.id.in_(story_ids))
        return {story.id: story for story in self._session.scalars(query)}

    def count(self) -> int:
        return self._session.scalar(select(func.count()).select_from(Story)) or 0

    def list_all(self) -> list[Story]:
        return list(self._session.scalars(select(Story).order_by(Story.id)))

    def nearest(self, vector: list[float], limit: int) -> list[tuple[Story, float]]:
        """The stories closest to `vector` by cosine distance, nearest first, ties by id.
        Stories without an embedding are left out."""
        distance = Story.embedding.cosine_distance(vector)
        query = (
            select(Story, distance)
            .where(Story.embedding.is_not(None))
            .order_by(distance, Story.id)
            .limit(limit)
        )
        # A savepoint, so a failed search leaves the caller's transaction usable.
        with self._session.begin_nested():
            return [(story, value) for story, value in self._session.execute(query)]

    def set_text(self, story: Story, text: str, content_hash: str) -> None:
        """Replace the story's text in place. The caller sets the new embedding and commits."""
        story.text = text
        story.content_hash = content_hash
        self._session.flush()

    def set_embedding(self, story: Story, embedding: list[float], model: str) -> None:
        """Store the vector with the model that made it. The caller commits."""
        story.embedding = embedding
        story.embedding_model = model
        self._session.flush()

    def commit(self) -> None:
        self._session.commit()
