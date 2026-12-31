"""The pure functions that make the LLM calls.

They take an `AIClient`, make one call and return validated output. They touch no database: the
service around each one gathers the inputs and saves the result, and the eval (feature 16) calls
these directly with an in-memory log sink.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.prompts import (
    PromptModule,
    posting_analysis,
    posting_analysis_v2,
    story_bullets,
    story_disagreements,
    tailor_resume_v5,
    tailor_resume_v6,
)
from app.ai.schemas import (
    Disagreements,
    PostingAnalysisOutput,
    PostingPageOutput,
    Requirement,
    StoryBullets,
    TailoredResume,
    TailoredResumeWithStories,
)
from app.ai.types import AIClient, AIResult
from app.models import AIFeature, Story
from app.services.retrieval import RetrievedExample, format_examples

MAX_KEYWORDS = 25
STORY_ID_PREFIX = "STORY-"


@dataclass(frozen=True)
class GivenStory:
    """A story as it was given to the tailoring model."""

    id: int
    title: str
    employer: str
    text: str

    @property
    def label(self) -> str:
        return f"{STORY_ID_PREFIX}{self.id}"


def analyze(
    client: AIClient, *, posting_text: str, application_id: int | None
) -> AIResult[PostingAnalysisOutput]:
    """Extract requirements and keywords from a posting. One call, logged by the client.

    The model's output is parsed and validated by the client. Lowercase, deduplication and the
    keyword cap are enforced here, in code. Extra keywords are trimmed, not treated as a
    failure. A failed call raises the client's `AIError`.
    """
    result = client.generate(
        feature=AIFeature.POSTING_ANALYSIS,
        prompt=posting_analysis.render(posting_text),
        output_model=PostingAnalysisOutput,
        application_id=application_id,
    )
    return AIResult(output=_normalize(result.output), ai_call_id=result.ai_call_id)


def read_page(client: AIClient, *, page_text: str) -> AIResult[PostingPageOutput]:
    """Find the job posting in the pasted text of a page. One call, logged by the client.

    Requirements and keywords get the same limits as in `analyze()`. The company, the role and
    the line ranges are returned as the model gave them: `services/intake.py` checks them. No
    application exists yet, so the call is logged without one.
    """
    result = client.generate(
        feature=AIFeature.POSTING_ANALYSIS,
        prompt=posting_analysis_v2.render(page_text),
        output_model=PostingPageOutput,
    )
    limited = _normalize(result.output)
    output = result.output.model_copy(
        update={"requirements": limited.requirements, "keywords": limited.keywords}
    )
    return AIResult(output=output, ai_call_id=result.ai_call_id)


def tailor(
    client: AIClient,
    *,
    base_resume: str,
    posting_text: str,
    keywords: list[str],
    application_id: int | None,
    examples: Sequence[RetrievedExample] = (),
    prompt: PromptModule = tailor_resume_v5,
) -> AIResult[TailoredResume]:
    """Write a tailored resume from the base resume, the posting and the keywords of its analysis.

    One call, logged by the client. The output is the model's structure, validated by the
    client; the Markdown is rendered from it by `render_tailored_markdown()`. A failed call
    raises the client's `AIError`.

    `examples` are past approved resumes that show style and emphasis only. They fill the
    prompt's examples section, which is part of the prompt, so the version does not change, and
    their resume ids are logged on the call. With none, the section stays empty.

    `prompt` is the tailoring prompt module. It defaults to v1, which is what the app runs: the
    services do not pass it. Only the eval passes another one (v2), to measure it.
    """
    return client.generate(
        feature=AIFeature.TAILOR_RESUME,
        prompt=prompt.render(
            base_resume, posting_text, keywords, examples=format_examples(examples)
        ),
        output_model=TailoredResume,
        application_id=application_id,
        retrieved_example_ids=[example.resume_id for example in examples],
    )


def tailor_with_stories(
    client: AIClient,
    *,
    base_resume: str,
    posting_text: str,
    keywords: list[str],
    stories: Sequence[GivenStory],
    application_id: int | None,
    examples: Sequence[RetrievedExample] = (),
) -> AIResult[TailoredResumeWithStories]:
    """`tailor()` with the storybank stories: prompt v6, whose bullets name the stories they
    used. One call, logged by the client. The output is as the model gave it: the caller drops
    ids it was not given."""
    return client.generate(
        feature=AIFeature.TAILOR_RESUME,
        prompt=tailor_resume_v6.render(
            base_resume,
            posting_text,
            keywords,
            # The first entry is the notice for prompts without stories; v6 has its own.
            format_examples(examples)[1:],
            [f"[{s.label}] {s.title}\nEmployer: {s.employer}\n{s.text}" for s in stories],
        ),
        output_model=TailoredResumeWithStories,
        application_id=application_id,
        retrieved_example_ids=[example.resume_id for example in examples],
    )


def find_disagreements(
    client: AIClient, *, resume: str, stories: Sequence[Story], retrieved_ids: list[int]
) -> AIResult[Disagreements]:
    """List the facts where the resume and a story disagree. One call, logged by the client.

    `resume` is the numbered resume. `retrieved_ids` are the ids of the stories retrieval
    returned, logged on the call.
    """
    return client.generate(
        feature=AIFeature.STORY_DISAGREEMENTS,
        prompt=story_disagreements.render(resume=resume, stories=_format_stories(stories)),
        output_model=Disagreements,
        retrieved_example_ids=retrieved_ids,
    )


def write_bullets(
    client: AIClient,
    *,
    posting_text: str,
    resume: str,
    stories: Sequence[Story],
    decisions: Sequence[tuple[str, str, str]],
    retrieved_ids: list[int],
) -> AIResult[StoryBullets]:
    """Write resume bullets from the numbered resume and the stories. One call, logged.

    Each decision is (topic, version to use, version not to state). The output is the model's
    structure as it came: the service checks the cited ids and the counts.
    """
    chosen = "\n".join(
        f"- {topic}\n  Use: {use}\n  Do not state: {avoid}" for topic, use, avoid in decisions
    )
    return client.generate(
        feature=AIFeature.STORY_BULLETS,
        prompt=story_bullets.render(
            posting=posting_text,
            resume=resume,
            stories=_format_stories(stories),
            decisions=chosen,
        ),
        output_model=StoryBullets,
        retrieved_example_ids=retrieved_ids,
    )


def _format_stories(stories: Sequence[Story]) -> str:
    return "\n\n".join(
        f"[S{story.id}] {story.title}\nEmployer: {story.employer}\n{story.text}"
        for story in stories
    )


def _normalize(output: PostingAnalysisOutput | PostingPageOutput) -> PostingAnalysisOutput:
    requirements = [
        Requirement(text=text, category=requirement.category)
        for requirement in output.requirements
        if (text := requirement.text.strip())
    ]
    # dict.fromkeys drops duplicates and keeps the first occurrence's position.
    keywords = list(
        dict.fromkeys(k for keyword in output.keywords if (k := keyword.strip().lower()))
    )
    return PostingAnalysisOutput(requirements=requirements, keywords=keywords[:MAX_KEYWORDS])
