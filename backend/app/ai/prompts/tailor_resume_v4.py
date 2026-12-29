"""Prompt tailor_resume, version v4: v3 plus one rule on how a job title is copied.

v3 wrote "Senior Software Engineer (Contract via TEKsystems)" where the base resume has the
dates between the title and the note. The guardrail rightly flags a phrase the base resume does
not hold. The note is kept as a bullet, so a contract job does not read as direct employment.
Nothing else changes: the inputs, the output schema and `render()` are v1's. The app runs this
version.

v3 is not edited; changing a prompt means a new version.
"""

from collections.abc import Sequence

from app.ai.prompts import RenderedPrompt, tailor_resume_v3

VERSION = "v4"

_RULE = """\
- A job title is one unbroken piece of the base resume. Never join separated parts, reorder them \
or add words or punctuation. A note that the dates separate from the title, such as a contract \
or agency, stays out of the title: give it as that job's first bullet, in the base resume's \
words. Where one line lists several titles with their dates, copy that line whole.
"""

_BEFORE = "- <keywords> are what the posting asks for."
SYSTEM = tailor_resume_v3.SYSTEM.replace(_BEFORE, _RULE + _BEFORE)


def render(
    base_resume: str,
    posting_text: str,
    keywords: Sequence[str],
    examples: Sequence[str] = (),
) -> RenderedPrompt:
    v3 = tailor_resume_v3.render(base_resume, posting_text, keywords, examples)
    return RenderedPrompt(version=VERSION, system=SYSTEM, user=v3.user)
