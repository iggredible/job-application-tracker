from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Story


class StoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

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

    def list_all(self) -> list[Story]:
        return list(self._session.scalars(select(Story).order_by(Story.id)))

    def set_embedding(self, story: Story, embedding: list[float], model: str) -> None:
        """Store the vector with the model that made it. The caller commits."""
        story.embedding = embedding
        story.embedding_model = model
        self._session.flush()

    def commit(self) -> None:
        self._session.commit()
