"""Output schemas for the LLM calls.

Limits such as lowercase, deduplication and the keyword cap are not part of these schemas.
Structured outputs support only part of JSON Schema, so code enforces them after parsing.
"""

import enum

from pydantic import BaseModel


class RequirementCategory(enum.Enum):
    MUST_HAVE = "must_have"
    NICE_TO_HAVE = "nice_to_have"


class Requirement(BaseModel):
    text: str
    category: RequirementCategory


class PostingAnalysisOutput(BaseModel):
    requirements: list[Requirement]
    keywords: list[str]


class LineRange(BaseModel):
    start: int  # counted from 1, both ends included
    end: int


class PostingPageOutput(BaseModel):
    company: str | None
    role: str | None
    posting_lines: list[LineRange]
    requirements: list[Requirement]
    keywords: list[str]


class Experience(BaseModel):
    employer: str
    title: str
    dates: str
    bullets: list[str]


class TailoredResume(BaseModel):
    summary: str
    experiences: list[Experience]
    skills: list[str]


class TailoredBullet(BaseModel):
    text: str
    story_ids: list[str]


class StoryExperience(BaseModel):
    employer: str
    title: str
    dates: str
    bullets: list[TailoredBullet]


class TailoredResumeWithStories(BaseModel):
    """What `tailor_resume` v6 returns: each bullet names the stories it used."""

    summary: str
    experiences: list[StoryExperience]
    skills: list[str]


class StoryBullet(BaseModel):
    job_id: str
    text: str
    source_ids: list[str]


class StoryBullets(BaseModel):
    bullets: list[StoryBullet]


class Disagreement(BaseModel):
    topic: str
    resume_id: str | None  # None when the resume states the fact outside its bullets
    story_id: str
    resume_version: str
    story_version: str


class Disagreements(BaseModel):
    disagreements: list[Disagreement]
