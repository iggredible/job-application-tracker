from dataclasses import asdict

from app.ai.types import AIClient
from app.core.clock import Clock, utc_now
from app.models import AIFeature, Resume, ReviewStatus
from app.repositories.applications import ApplicationRepository
from app.repositories.locks import GenerationLockRepository
from app.repositories.posting_analyses import PostingAnalysisRepository
from app.repositories.resumes import ResumeRepository
from app.services.analysis import analysis_for_tailoring
from app.services.applications import ApplicationNotFound
from app.services.generation import tailor, tailor_with_stories
from app.services.guardrail import NO_SUPPORT, check
from app.services.rendering import render_tailored_markdown
from app.services.resume_review import TailoredDraft, present
from app.services.retrieval import ExampleRetriever
from app.services.story_sources import StorySearch, clean, support_of, to_plain
from app.services.transitions import GuardContext, run_guards


class TailoringBlocked(Exception):
    """A guard refused to start a tailoring. `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class TailoringInProgress(Exception):
    """A tailoring for this application is already running."""


class TailoredResumeService:
    def __init__(
        self,
        resumes: ResumeRepository,
        analyses: PostingAnalysisRepository,
        applications: ApplicationRepository,
        locks: GenerationLockRepository,
        retriever: ExampleRetriever,
        stories: StorySearch,
        clock: Clock = utc_now,
    ) -> None:
        self._resumes = resumes
        self._analyses = analyses
        self._applications = applications
        self._locks = locks
        self._retriever = retriever
        self._stories = stories
        self._clock = clock

    def run(self, application_id: int, ai: AIClient) -> TailoredDraft:
        """Make one AI call and save the result as a draft tailored resume.

        The guards run first, so a refused request makes no call. The lock is held in this
        transaction until the draft is saved (or the call fails), so a second request for the
        same application is refused. A failed call saves nothing: the client has already logged
        it in its own transaction. The guardrail check runs on the output in this same call, and
        its flags are saved as generated.

        Past approved resumes with similar postings go in as examples. The search is a read in
        this transaction and makes no AI call; with no match the call has no examples, and an
        error in the search fails the request before any call is made.

        The storybank search comes next and never fails the request. With a usable story the
        call is prompt v6, without one it is v5 as before; either way the stories given, or the
        reason for none, are saved on the draft.
        """
        application = self._applications.get(application_id)
        if application is None:
            raise ApplicationNotFound
        analysis = analysis_for_tailoring(self._analyses.list_for_application(application_id))
        base = self._resumes.get_base()
        failure = run_guards(
            "start_tailoring",
            GuardContext(application=application, analysis=analysis, base_resume=base),
        )
        if failure is not None:
            self._resumes.rollback()
            raise TailoringBlocked(failure.reason)
        if not self._locks.try_lock(AIFeature.TAILOR_RESUME, application_id):
            self._resumes.rollback()
            raise TailoringInProgress

        try:
            examples = self._retriever.find(
                analysis.keywords, exclude_application_id=application_id
            )
            sources = self._stories.find(application.posting_text, base.content_markdown)
            inputs = {
                "base_resume": base.content_markdown,
                "posting_text": application.posting_text,
                "keywords": analysis.keywords,
                "application_id": application_id,
                "examples": examples,
            }
            if sources.stories:
                result = tailor_with_stories(ai, stories=sources.stories, **inputs)
                output = clean(result.output, sources.stories)
                tailored = to_plain(output)
                support = support_of(output, sources.stories)
            else:
                result = tailor(ai, **inputs)
                output = tailored = result.output
                support = NO_SUPPORT
            markdown = render_tailored_markdown(base.content_markdown, tailored)
            flags = check(tailored, base.content_markdown, analysis.keywords, support)
            now = self._clock()
            resume = self._resumes.add_draft(
                Resume(
                    application_id=application_id,
                    ai_call_id=result.ai_call_id,
                    content_json=output.model_dump(mode="json"),
                    story_sources=sources.to_json(),
                    draft_markdown=markdown,
                    content_markdown=markdown,
                    guardrail_flags=[asdict(flag) for flag in flags],
                    status=ReviewStatus.DRAFT,
                    created_at=now,
                    updated_at=now,
                )
            )
            self._resumes.commit()
        except Exception:
            self._resumes.rollback()  # also releases the lock
            raise
        self._resumes.refresh(resume)
        # The new draft is the newest, so it is the first of the list, pending and displayed.
        return self.list_for_application(application_id)[0]

    def list_for_application(self, application_id: int) -> list[TailoredDraft]:
        """Newest first, each with its current flags, its outcome and whether it is displayed."""
        if self._applications.get(application_id) is None:
            raise ApplicationNotFound
        resumes = self._resumes.list_tailored_for_application(application_id)
        analysis = analysis_for_tailoring(self._analyses.list_for_application(application_id))
        keywords = analysis.keywords if analysis else []
        return present(resumes, self._resumes.get_base(), keywords)
