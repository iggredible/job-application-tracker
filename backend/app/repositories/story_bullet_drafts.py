from sqlalchemy.orm import Session

from app.models import StoryBulletDraft


class StoryBulletDraftRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, draft: StoryBulletDraft) -> StoryBulletDraft:
        """Insert the row and flush so its id is available. The caller commits."""
        self._session.add(draft)
        self._session.flush()
        return draft

    def get_for_update(self, draft_id: int) -> StoryBulletDraft | None:
        """The draft, locked until this transaction ends so two decisions cannot both act."""
        return self._session.get(
            StoryBulletDraft, draft_id, with_for_update=True, populate_existing=True
        )

    def commit(self) -> None:
        self._session.commit()
