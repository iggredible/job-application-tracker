from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.types import AIClient, AIError
from app.api.ai import get_ai_client
from app.api.applications import get_clock, read_application
from app.api.applications import get_service as get_application_service
from app.core.clock import Clock
from app.core.db import get_session
from app.repositories.posting_analyses import PostingAnalysisRepository
from app.schemas.application import ApplicationRead, PageIntake
from app.services.applications import ApplicationService
from app.services.intake import PostingIntakeService

router = APIRouter(tags=["intake"])


def get_service(
    session: Session = Depends(get_session),
    applications: ApplicationService = Depends(get_application_service),
    clock: Clock = Depends(get_clock),
) -> PostingIntakeService:
    return PostingIntakeService(applications, PostingAnalysisRepository(session), clock)


@router.post(
    "/applications/intake",
    response_model=ApplicationRead,
    status_code=201,
    responses={
        422: {"description": "The text is blank or too long, or the link is not http(s)."},
        502: {"description": "The AI call failed. It is logged, and nothing was saved."},
        503: {"description": "The AI key or model is not configured."},
    },
)
def intake(
    data: PageIntake,
    service: PostingIntakeService = Depends(get_service),
    ai: AIClient = Depends(get_ai_client),
) -> ApplicationRead:
    """Read the pasted text of a job page with one AI call, and save an application with a draft
    posting analysis."""
    try:
        return read_application(service.run(data.text, data.posting_url, ai))
    except AIError:
        # The detail is in ai_calls.error. The user only needs to know to try again.
        raise HTTPException(
            status_code=502, detail="The page could not be read. Try again."
        ) from None
