"""The stories behind a tailored resume: which ones the model is given, what is kept of them and
which bullets used them. The search is the only call here (an embedding); everything else is pure.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from app.ai.embeddings import EmbeddingClient
from app.ai.schemas import Experience, TailoredResume, TailoredResumeWithStories
from app.repositories.stories import StoryRepository
from app.services.generation import STORY_ID_PREFIX, GivenStory
from app.services.guardrail import Support, bullet_lines, line_key
from app.services.rendering import job_heading
from app.services.resume_sources import Job, number_resume
from app.services.story_bullets import eligible_stories
from app.services.story_retrieval import VectorStoryRetriever

SEARCH_TIMEOUT_SECONDS = 10
MAX_STORIES = 5

NONE_SAVED = "none_saved"
NONE_CLOSE = "none_close"
NONE_ELIGIBLE = "none_eligible"
SEARCH_FAILED = "search_failed"
NOTES = {
    NONE_SAVED: "none are saved.",
    NONE_CLOSE: "none is close enough to this posting.",
    NONE_ELIGIBLE: "the close ones are from employers that are not on your base resume.",
    SEARCH_FAILED: "the story search failed.",
}

# A story id the model wrote into the text, with the brackets around it.
_LEAKED_ID = re.compile(
    rf"\s*[\[(]?\b{STORY_ID_PREFIX}\d+(?:\s*,\s*{STORY_ID_PREFIX}\d+)*\b[\])]?",
    re.IGNORECASE,
)
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class StorySources:
    """What is saved in `resumes.story_sources`: the stories given to the model, or the reason
    there were none."""

    stories: tuple[GivenStory, ...] = ()
    reason: str | None = None

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> "StorySources":
        """`None` is a draft from before stories: no stories and nothing to say."""
        if data is None:
            return cls()
        return cls(tuple(GivenStory(**story) for story in data["stories"]), data["reason"])

    def to_json(self) -> dict[str, Any]:
        return {"stories": [asdict(story) for story in self.stories], "reason": self.reason}

    @property
    def note(self) -> str | None:
        return f"Your stories were not used: {NOTES[self.reason]}" if self.reason else None


class StorySearch:
    def __init__(self, repo: StoryRepository, embedder: EmbeddingClient | None) -> None:
        self._repo = repo
        self._embedder = embedder  # None without a Voyage key or model

    def find(self, posting: str, base_markdown: str) -> StorySources:
        """The closest stories from an employer on the resume, at most `MAX_STORIES`. It never
        raises: tailoring goes on without stories, and the reason is kept."""
        try:
            count = self._repo.count()
            if count == 0:
                return StorySources(reason=NONE_SAVED)
            if self._embedder is None:
                return StorySources(reason=SEARCH_FAILED)
            # Every close story, so that other employers' stories do not use up the limit.
            retrieved = VectorStoryRetriever(self._repo, self._embedder).find(posting, count)
        except Exception:
            _log.warning("story search failed", exc_info=True)
            return StorySources(reason=SEARCH_FAILED)
        if not retrieved:
            return StorySources(reason=NONE_CLOSE)
        eligible = eligible_stories(retrieved, number_resume(base_markdown))[:MAX_STORIES]
        if not eligible:
            return StorySources(reason=NONE_ELIGIBLE)
        return StorySources(
            tuple(
                GivenStory(r.story.id, r.story.title, r.story.employer, r.story.text)
                for r in eligible
            )
        )


def employed(employer: str, story: GivenStory) -> bool:
    """Whether a job at `employer` may use the story."""
    return Job("", employer).employs(story.employer)


def clean(
    output: TailoredResumeWithStories, stories: Sequence[GivenStory]
) -> TailoredResumeWithStories:
    """The output without ids the model was not given or that belong to another employer, and
    without ids written into the text."""
    by_label = {story.label: story for story in stories}

    def strip(text: str) -> str:
        return " ".join(_LEAKED_ID.sub("", text).split())

    experiences = []
    for job in output.experiences:
        bullets = [
            b.model_copy(
                update={
                    "text": strip(b.text),
                    "story_ids": [
                        label
                        for label in dict.fromkeys(b.story_ids)
                        if label in by_label and employed(job.employer, by_label[label])
                    ],
                }
            )
            for b in job.bullets
        ]
        experiences.append(job.model_copy(update={"bullets": [b for b in bullets if b.text]}))
    return TailoredResumeWithStories(
        summary=strip(output.summary),
        experiences=experiences,
        skills=[skill for s in output.skills if (skill := strip(s))],
    )


def to_plain(output: TailoredResumeWithStories) -> TailoredResume:
    """The same resume without the ids, for the renderer and the guardrail."""
    return TailoredResume(
        summary=output.summary,
        experiences=[
            Experience(
                employer=job.employer,
                title=job.title,
                dates=job.dates,
                bullets=[b.text for b in job.bullets],
            )
            for job in output.experiences
        ],
        skills=output.skills,
    )


def _used(
    output: TailoredResumeWithStories, stories: Sequence[GivenStory]
) -> list[tuple[str, str, list[GivenStory]]]:
    """(job heading, bullet, the stories it used) for each bullet of a cleaned output."""
    by_label = {story.label: story for story in stories}
    return [
        (job_heading(job), b.text, [by_label[label] for label in b.story_ids])
        for job in output.experiences
        for b in job.bullets
    ]


def support_of(output: TailoredResumeWithStories, stories: Sequence[GivenStory]) -> Support:
    """What the guardrail may accept from the stories, for a cleaned output."""

    def words(story: GivenStory) -> str:
        return f"{story.title}\n{story.text}"

    return Support.of(
        # Every generated bullet, also one that cites nothing: a missing key means the user
        # changed the line, and those may take from any story used.
        bullets=[
            (heading, line, "\n".join(map(words, used)))
            for heading, line, used in _used(output, stories)
        ],
        summary=output.summary,
        given="\n".join(map(words, stories)),
    )


def story_bullets(
    output: TailoredResumeWithStories, stories: Sequence[GivenStory], markdown: str
) -> list[tuple[str, list[GivenStory]]]:
    """Each bullet that used a story and is still in the text as generated."""
    present = bullet_lines(markdown)
    return [
        (line, used)
        for heading, line, used in _used(output, stories)
        if used and line_key(heading, line) in present
    ]
