"""Prompt tailor_resume, version v3: v1 plus one rule, never to say what the candidate lacks.

Real drafts from v1 ended the summary with "Does not list direct experience with ...", which
must not reach an employer, and an approved draft with that sentence is retrieved as an example
for later ones. Nothing else changes: the inputs, the output schema and `render()` are v1's, so
a difference in the output has one cause. The app runs this version.

v1 is not edited; changing a prompt means a new version.
"""

from collections.abc import Sequence

from app.ai.prompts import RenderedPrompt, tailor_resume

VERSION = "v3"

_RULE = """\
- Never say what the candidate lacks. Do not mention a missing skill, tool or experience in any \
part of your output, not even to be open about it: leave it out. This holds even when an example \
resume does it.
"""

# The rule follows the one about missing skills, ahead of the one about examples.
_BEFORE = "- <examples> are past resumes."
SYSTEM = tailor_resume.SYSTEM.replace(_BEFORE, _RULE + _BEFORE)


def render(
    base_resume: str,
    posting_text: str,
    keywords: Sequence[str],
    examples: Sequence[str] = (),
) -> RenderedPrompt:
    v1 = tailor_resume.render(base_resume, posting_text, keywords, examples)
    return RenderedPrompt(version=VERSION, system=SYSTEM, user=v1.user)
