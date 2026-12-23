from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.types import AIError
from app.api.ai import get_embedding_client
from app.core.db import get_session
from app.repositories.stories import StoryRepository
from app.schemas.story import StoryRead, StoryWrite
from app.services.stories import StoryNotFound, StoryService

router = APIRouter(prefix="/stories", tags=["stories"])


def get_service(session: Session = Depends(get_session)) -> StoryService:
    return StoryService(StoryRepository(session))


@router.get("", response_model=list[StoryRead])
def list_stories(service: StoryService = Depends(get_service)) -> list[StoryRead]:
    return [StoryRead.model_validate(story) for story in service.list_all()]


@router.put(
    "/{story_id}",
    response_model=StoryRead,
    responses={
        404: {"description": "No such story."},
        502: {"description": "The embedding call failed. It is logged, and nothing was saved."},
        503: {"description": "The embedding key or model is not configured."},
    },
)
def save_story(
    story_id: int,
    data: StoryWrite,
    service: StoryService = Depends(get_service),
    embedder: EmbeddingClient = Depends(get_embedding_client),
) -> StoryRead:
    """Replace a story's text and embed it again. Unchanged text makes no embedding call."""
    try:
        return StoryRead.model_validate(service.save_text(story_id, data.text, embedder))
    except StoryNotFound:
        raise HTTPException(status_code=404, detail="story not found") from None
    except AIError:
        raise HTTPException(status_code=502, detail="The story was not saved. Try again.") from None
