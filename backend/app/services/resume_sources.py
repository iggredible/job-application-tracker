"""Give each base resume bullet an id and note which job it belongs to, by plain code. No AI.

A job is a heading with bullets inside the Experience section. A resume with no such section
treats every heading with bullets as a job. Headings are kept as written, not parsed into
employer and title.
"""

import re
from dataclasses import dataclass

from app.services.rendering import find_headings

_ITEM = re.compile(r"^(\s*(?:[-*+]|\d+[.)])[ \t]+)(.*\S)\s*$")
_FENCE = re.compile(r"^ {0,3}(```|~~~)")


@dataclass(frozen=True)
class Job:
    id: str
    heading: str

    def employs(self, employer: str | None) -> bool:
        """Whether the heading names this employer, as whole words."""
        if not employer or not employer.strip():
            return False
        pattern = rf"(?<!\w){re.escape(employer.strip())}(?!\w)"
        return re.search(pattern, self.heading, re.IGNORECASE) is not None


@dataclass(frozen=True)
class ResumeBullet:
    id: str
    text: str
    heading: str
    job_id: str | None  # None outside the jobs, such as a skills list


@dataclass(frozen=True)
class ResumeSources:
    numbered: str  # the whole resume, with [J1] and [R1] ids in place
    bullets: list[ResumeBullet]
    jobs: list[Job]


def _plain(heading: str) -> str:
    return heading.replace("**", "").strip()


def number_resume(markdown: str) -> ResumeSources:
    lines = markdown.replace("\r\n", "\n").split("\n")
    headings = {index: (level, name) for index, level, name in find_headings(lines)}
    experience = next(((i, lv) for i, (lv, name) in headings.items() if "experience" in name), None)

    def in_experience(index: int) -> bool:
        if experience is None:
            return True
        start, level = experience
        end = next((i for i, (lv, _) in headings.items() if i > start and lv <= level), len(lines))
        return start <= index < end

    bullets: list[ResumeBullet] = []
    jobs: dict[int, Job] = {}  # by the line of its heading
    out: list[str] = []
    current: int | None = None  # the line of the heading above
    fenced = continuing = False
    for index, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
            continuing = False
        elif not fenced and index in headings:
            current, continuing = index, False
        elif not fenced and current is not None and (item := _ITEM.match(line)):
            heading = _plain(lines[current].lstrip("#").strip().rstrip("#"))
            job = None
            if in_experience(current):
                job = jobs.setdefault(current, Job(f"J{len(jobs) + 1}", heading))
            bullet_id = f"R{len(bullets) + 1}"
            bullets.append(ResumeBullet(bullet_id, item[2], heading, job.id if job else None))
            line = f"{item[1]}[{bullet_id}] {item[2]}"
            continuing = True
        elif continuing and line.startswith((" ", "\t")) and line.strip():
            last = bullets[-1]
            bullets[-1] = ResumeBullet(
                last.id, f"{last.text} {line.strip()}", last.heading, last.job_id
            )
        else:
            continuing = False
        out.append(line)

    for index, job in jobs.items():
        marks, _, title = out[index].partition(" ")
        out[index] = f"{marks} [{job.id}] {title.strip()}"
    return ResumeSources("\n".join(out), bullets, list(jobs.values()))
