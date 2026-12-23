"""Does every bullet trace to the sources it cites? Plain code, no AI.

Numbers and names are matched as whole words, the way the resume guardrail matches them. The
check does not see invented skills, employers that no source names, or a disputed fact that was
reworded without its numbers.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.schemas import StoryBullet
from app.services.guardrail import found, normalize, numbers
from app.services.story_bullets import versions


@dataclass(frozen=True)
class Source:
    id: str
    text: str
    employer: str | None


@dataclass(frozen=True)
class Failure:
    bullet: int  # counted from 1
    kind: str
    message: str


def check(
    bullets: Sequence[StoryBullet], sources: Sequence[Source], decisions: Sequence[dict]
) -> list[Failure]:
    """Every failure in every bullet. `sources` are all the sources the model was given, and
    `decisions` are the settled disagreements, as `settle()` returns them."""
    by_id = {source.id: source for source in sources}
    employers = list(dict.fromkeys(s.employer for s in sources if s.employer))
    failures: list[Failure] = []
    for position, bullet in enumerate(bullets, start=1):
        failures.extend(
            Failure(position, kind, message)
            for kind, message in _problems(bullet, by_id, employers, decisions)
        )
    return failures


def _problems(
    bullet: StoryBullet,
    by_id: dict[str, Source],
    employers: list[str],
    decisions: Sequence[dict],
) -> list[tuple[str, str]]:
    cited_ids = list(dict.fromkeys(bullet.source_ids))
    problems = [] if cited_ids else [("no_source", "cites no source")]
    problems += [
        ("unknown_source", f"cites {i}, which it was not given")
        for i in cited_ids
        if i not in by_id
    ]

    cited_text = "\n".join(by_id[i].text for i in cited_ids if i in by_id)
    known = {key for _, key in numbers(cited_text)}
    problems += [
        ("number", f'number "{token}" is not in its cited sources')
        for token, key in dict.fromkeys(numbers(bullet.text))
        if key not in known
    ]

    text, cited = normalize(bullet.text), normalize(cited_text)
    problems += [
        ("employer", f'employer "{name}" is not in its cited sources')
        for name in employers
        if found(text, name) and not found(cited, name)
    ]

    for decision in decisions:
        if {decision["resume_id"], decision["story_id"]} & set(cited_ids):
            topic, use, avoid = versions(decision)
            if _states(bullet.text, avoid, use):
                problems.append(("disputed", f'states "{avoid}" for {topic}; picked "{use}"'))
    return problems


def _states(text: str, avoid: str, use: str) -> bool:
    """Whether the text states the version that was not picked.

    The numbers only that version has give it away. With none, its whole phrase does, unless
    the picked version holds that phrase too.
    """
    only = {key for _, key in numbers(avoid)} - {key for _, key in numbers(use)}
    if only:
        return bool(only & {key for _, key in numbers(text)})
    phrase = avoid.strip(" .")
    return found(normalize(text), phrase) and not found(normalize(use), phrase)
