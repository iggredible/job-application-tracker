"""Resume bullets from the base resume and the storybank, and the user's decision on them.

The base resume is the primary source of facts and the storybank is an added one, for these
bullets only. The model writes; code checks every id it cites and holds the counts.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.ai.schemas import Disagreement, StoryBullet
from app.ai.types import AIClient
from app.core.clock import Clock, utc_now
from app.models import ReviewStatus, Story, StoryBulletDraft
from app.repositories.resumes import ResumeRepository
from app.repositories.story_bullet_drafts import StoryBulletDraftRepository
from app.services.generation import find_disagreements, write_bullets
from app.services.resume_sources import Job, ResumeSources, number_resume
from app.services.review import apply_decision
from app.services.story_retrieval import EmptyPostingError, RetrievedStory, StoryRetriever

MIN_PER_JOB = 2
MAX_PER_JOB = 6
MAX_TOTAL = 10

RESUME, STORY = "resume", "story"

# Asks the user which version of a disputed fact to use, and returns RESUME or STORY. The second
# argument is the ids the model was never given, empty for a verified disagreement.
type Chooser = Callable[[Disagreement, list[str]], str]


class StoryBulletsError(Exception):
    """Bullets cannot be written. The message is for the user."""


class DraftNotFound(Exception):
    """No draft has this id."""


@dataclass(frozen=True)
class WrittenBullets:
    draft: StoryBulletDraft
    sources: ResumeSources
    stories: dict[str, Story]  # the stories given to the model, by source id
    left_out: list[str]  # titles of retrieved stories that no job's employer matches


class StoryBulletService:
    def __init__(
        self,
        drafts: StoryBulletDraftRepository,
        resumes: ResumeRepository,
        retriever: StoryRetriever,
        client: AIClient,
    ) -> None:
        self._drafts = drafts
        self._resumes = resumes
        self._retriever = retriever
        self._client = client

    def write(self, posting: str, choose: Chooser) -> WrittenBullets:
        """Write and save a draft. Nothing is saved unless every step works, so a failed call
        or a stopped question leaves it safe to run again."""
        if not posting.strip():
            raise EmptyPostingError("The job posting is empty.")
        base = self._resumes.get_base()
        if base is None:
            raise StoryBulletsError("There is no base resume. Save one first.")
        sources = number_resume(base.content_markdown)
        if not sources.jobs:
            raise StoryBulletsError(
                "The base resume has no jobs with bullets. Put each job under its own heading."
            )

        retrieved = self._retriever.find(posting)
        eligible = eligible_stories(retrieved, sources)
        stories = [r.story for r in eligible]
        retrieved_ids = [r.story.id for r in retrieved]

        decisions = self._settle(sources, stories, retrieved_ids, choose) if stories else []
        result = write_bullets(
            self._client,
            posting_text=posting,
            resume=sources.numbered,
            stories=stories,
            decisions=[versions(d) for d in decisions],
            retrieved_ids=retrieved_ids,
        )
        bullets, flags = check_bullets(result.output.bullets, sources, eligible)
        draft = self._drafts.add(
            StoryBulletDraft(
                posting=posting,
                bullets=bullets,
                flags=flags,
                decisions=decisions,
                ai_call_id=result.ai_call_id,
            )
        )
        self._drafts.commit()
        return WrittenBullets(
            draft=draft,
            sources=sources,
            stories={f"S{s.id}": s for s in stories},
            left_out=[r.story.title for r in retrieved if r not in eligible],
        )

    def _settle(
        self,
        sources: ResumeSources,
        stories: list[Story],
        retrieved_ids: list[int],
        choose: Chooser,
    ) -> list[dict]:
        found = find_disagreements(
            self._client, resume=sources.numbered, stories=stories, retrieved_ids=retrieved_ids
        ).output.disagreements
        return settle(found, sources, stories, choose)


def eligible_stories(
    retrieved: Sequence[RetrievedStory], sources: ResumeSources
) -> list[RetrievedStory]:
    """The stories from an employer on the resume. Only these are given to the model."""
    return [r for r in retrieved if any(j.employs(r.story.employer) for j in sources.jobs)]


def settle(
    found: Sequence[Disagreement],
    sources: ResumeSources,
    stories: Sequence[Story],
    choose: Chooser,
) -> list[dict]:
    """Ask which version of each disagreement to use. An id the model was never given leaves it
    unverified."""
    resume_ids = {b.id for b in sources.bullets}
    story_ids = {f"S{s.id}" for s in stories}
    decisions = []
    for item in found:
        unknown = [
            source_id
            for source_id, known in ((item.resume_id, resume_ids), (item.story_id, story_ids))
            if source_id is not None and source_id not in known
        ]
        chosen = choose(item, unknown)
        decisions.append({**item.model_dump(), "chosen": chosen, "verified": not unknown})
    return decisions


def versions(decision: dict) -> tuple[str, str, str]:
    """(topic, version to use, version not to state)."""
    use, avoid = decision["resume_version"], decision["story_version"]
    if decision["chosen"] == STORY:
        use, avoid = avoid, use
    return decision["topic"], use, avoid


def check_bullets(
    written: Sequence[StoryBullet], sources: ResumeSources, stories: Sequence[RetrievedStory]
) -> tuple[list[dict], list[dict]]:
    """The bullets to save, grouped by job, and their flags. Pure.

    A cited id is dropped, and the bullet flagged, when the model was never given it or it
    belongs to another job. Then each job is cut to MAX_PER_JOB and the whole to MAX_TOTAL, never
    taking a job below MIN_PER_JOB. Bullets with the closest stories are kept first, then
    resume-only bullets in the model's order.
    """
    jobs = {job.id: job for job in sources.jobs}
    resume_jobs = {b.id: b.job_id for b in sources.bullets}
    story_by_id = {f"S{r.story.id}": r for r in stories}
    checked = [_check(bullet, jobs, resume_jobs, story_by_id) for bullet in written]

    def rank(index: int) -> tuple[int, float, int]:
        distances = [
            story_by_id[i].distance for i in checked[index][0]["source_ids"] if i in story_by_id
        ]
        return (0, min(distances), index) if distances else (1, 0.0, index)

    by_job: dict[str, list[int]] = {}
    for index, (bullet, _) in enumerate(checked):
        by_job.setdefault(bullet["job_id"], []).append(index)
    kept = {job: sorted(indexes, key=rank)[:MAX_PER_JOB] for job, indexes in by_job.items()}
    while sum(map(len, kept.values())) > MAX_TOTAL:
        spare = [indexes[-1] for indexes in kept.values() if len(indexes) > MIN_PER_JOB]
        if not spare:
            break  # many jobs: the minimum for each wins over the total
        worst = max(spare, key=rank)
        kept[checked[worst][0]["job_id"]].remove(worst)

    order = [*jobs, *(job for job in kept if job not in jobs)]
    bullets: list[dict] = []
    flags: list[dict] = []
    for job in order:
        for index in sorted(kept.get(job, [])):
            bullet, problems = checked[index]
            bullets.append(bullet)
            flags.extend(
                {"bullet": len(bullets), "source_id": source_id, "message": message}
                for source_id, message in problems
            )
    return bullets, flags


def _check(
    bullet: StoryBullet,
    jobs: dict[str, Job],
    resume_jobs: dict[str, str | None],
    story_by_id: dict[str, RetrievedStory],
) -> tuple[dict, list[tuple[str | None, str]]]:
    job = jobs.get(bullet.job_id)
    problems: list[tuple[str | None, str]] = []
    if job is None:
        problems.append((None, f"{bullet.job_id} is not a job on your resume"))
    cited: list[str] = []
    for source_id in dict.fromkeys(bullet.source_ids):
        if source_id in resume_jobs:
            elsewhere = job is not None and resume_jobs[source_id] not in (None, job.id)
        elif source_id in story_by_id:
            elsewhere = job is not None and not job.employs(story_by_id[source_id].story.employer)
        else:
            problems.append((source_id, f"{source_id} was not given to the model"))
            continue
        if elsewhere:
            problems.append((source_id, f"{source_id} belongs to another job"))
        else:
            cited.append(source_id)
    if not cited:
        problems.append((None, "cites no source"))
    saved = {
        "job_id": bullet.job_id,
        "job": job.heading if job else None,
        "text": " ".join(bullet.text.split()),
        "source_ids": cited,
    }
    return saved, problems


class StoryBulletReviewService:
    def __init__(self, drafts: StoryBulletDraftRepository, clock: Clock = utc_now) -> None:
        self._drafts = drafts
        self._clock = clock

    def decide(self, draft_id: int, decision: ReviewStatus) -> StoryBulletDraft:
        """The user's approve or reject. Raises DraftNotFound or NotReviewable."""
        draft = self._drafts.get_for_update(draft_id)
        if draft is None:
            raise DraftNotFound
        apply_decision(draft, decision, self._clock())
        self._drafts.commit()
        return draft
