"""Prompt tailor_resume, version v5: v4 plus one rule on keeping the resume's keyword wording.

The eval's frontend-react fixture lost coverage on every run: the base resume says
"accessibility" and the rewritten summary said "accessible", which whole-word keyword matching
does not count. Nothing else changes: the inputs, the output schema and `render()` are v1's. The
app runs this version.

v4 is not edited; changing a prompt means a new version.
"""

from collections.abc import Sequence

from app.ai.prompts import RenderedPrompt, tailor_resume_v4

VERSION = "v5"

_RULE = """\
- A keyword that the base resume already contains stays in your output in exactly that form. \
When you rewrite a sentence that holds one, do not change its ending or swap in a synonym.
"""

_BEFORE = "- <examples> are past resumes."
SYSTEM = tailor_resume_v4.SYSTEM.replace(_BEFORE, _RULE + _BEFORE)


def render(
    base_resume: str,
    posting_text: str,
    keywords: Sequence[str],
    examples: Sequence[str] = (),
) -> RenderedPrompt:
    v4 = tailor_resume_v4.render(base_resume, posting_text, keywords, examples)
    return RenderedPrompt(version=VERSION, system=SYSTEM, user=v4.user)
