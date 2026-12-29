"""Turn the text of a job page into an application with a draft posting analysis.

The model says what is on the page. Code copies the posting out by line number, so its text is
word for word, and checks that the company and the role are really on the page.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlparse

from app.ai.schemas import LineRange, PostingPageOutput, Requirement
from app.ai.types import AIClient
from app.core.clock import Clock, utc_now
from app.models import PostingAnalysis, Source
from app.repositories.posting_analyses import PostingAnalysisRepository
from app.schemas.application import ApplicationCreate
from app.services.applications import (
    UNKNOWN_COMPANY,
    UNKNOWN_ROLE,
    ApplicationService,
    ApplicationView,
)
from app.services.generation import read_page
from app.services.guardrail import found, normalize


@dataclass(frozen=True)
class PagePosting:
    """The posting found on a page. A company or role that is not on the page is None."""

    company: str | None
    role: str | None
    posting_text: str
    requirements: list[Requirement]
    keywords: list[str]


def normalize_newlines(text: str) -> str:
    """Every line ending as one newline, so the lines the model counts are the lines we cut."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def cut_posting(page_text: str, ranges: Sequence[LineRange]) -> str:
    """The lines in `ranges` (counted from 1, both ends included), in page order, each once.

    A range outside the page is ignored and an end past the last line is cut back. With nothing
    left, the whole page is kept: too much text is better than a lost posting.
    """
    lines = page_text.split("\n")
    kept: set[int] = set()
    for item in ranges:
        kept.update(range(max(item.start, 1), min(item.end, len(lines)) + 1))
    posting = "\n".join(lines[n - 1] for n in sorted(kept)).strip()
    return posting or page_text.strip()


def _on_page(value: str | None, normalized_page: str) -> str | None:
    value = " ".join((value or "").split())
    return value if value and found(normalized_page, value) else None


def posting_from(output: PostingPageOutput, page_text: str) -> PagePosting:
    page = normalize(page_text)
    return PagePosting(
        company=_on_page(output.company, page),
        role=_on_page(output.role, page),
        posting_text=cut_posting(page_text, output.posting_lines),
        requirements=output.requirements,
        keywords=output.keywords,
    )


def source_of(posting_url: str | None) -> Source:
    host = (urlparse(posting_url).hostname or "") if posting_url else ""
    is_linkedin = host == "linkedin.com" or host.endswith(".linkedin.com")
    return Source.LINKEDIN if is_linkedin else Source.COMPANY_SITE


class PostingIntakeService:
    def __init__(
        self,
        applications: ApplicationService,
        analyses: PostingAnalysisRepository,
        clock: Clock = utc_now,
    ) -> None:
        self._applications = applications
        self._analyses = analyses
        self._clock = clock

    def run(self, text: str, posting_url: str | None, ai: AIClient) -> ApplicationView:
        """Make one AI call, then save the application and its draft analysis together. A failed
        call saves nothing: the client has already logged it in its own transaction."""
        page_text = normalize_newlines(text)
        result = read_page(ai, page_text=page_text)
        posting = posting_from(result.output, page_text)
        try:
            application = self._applications.add(
                ApplicationCreate(
                    company=posting.company or UNKNOWN_COMPANY,
                    role=posting.role or UNKNOWN_ROLE,
                    source=source_of(posting_url),
                    posting_url=posting_url,
                    posting_text=posting.posting_text,
                )
            )
            self._analyses.add(
                PostingAnalysis(
                    application_id=application.id,
                    ai_call_id=result.ai_call_id,
                    requirements=[
                        {"text": r.text, "category": r.category.value} for r in posting.requirements
                    ],
                    keywords=posting.keywords,
                    created_at=self._clock(),
                )
            )
            self._analyses.commit()
        except Exception:
            self._analyses.rollback()
            raise
        return self._applications.get(application.id)
