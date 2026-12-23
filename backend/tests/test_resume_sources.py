"""Ids for the base resume's bullets, and which job each belongs to."""

from app.services.resume_sources import number_resume

RESUME = """\
# Morgan Ellis

## Experience
### Backend Engineer — **Fernhill** Software (2021 — Present)
- Built APIs
  in Python
- Cut a report query

### Developer — Lakeshore Analytics (2018 — 2021)
* Wrote import scripts

## Skills
- Python

```
- not a bullet
```
"""


ENGINEER = "Backend Engineer — Fernhill Software (2021 — Present)"


def test_every_bullet_gets_an_id_in_order_and_keeps_its_heading() -> None:
    sources = number_resume(RESUME)

    assert [(b.id, b.text, b.heading, b.job_id) for b in sources.bullets] == [
        ("R1", "Built APIs in Python", ENGINEER, "J1"),
        ("R2", "Cut a report query", ENGINEER, "J1"),
        ("R3", "Wrote import scripts", "Developer — Lakeshore Analytics (2018 — 2021)", "J2"),
        ("R4", "Python", "Skills", None),
    ]
    assert [job.id for job in sources.jobs] == ["J1", "J2"]


def test_the_model_sees_the_whole_resume_with_the_ids_in_place() -> None:
    numbered = number_resume(RESUME).numbered

    assert "# Morgan Ellis" in numbered
    assert "### [J1] Backend Engineer — **Fernhill** Software (2021 — Present)" in numbered
    assert "- [R1] Built APIs\n  in Python\n- [R2] Cut a report query" in numbered
    assert "* [R3] Wrote import scripts" in numbered
    assert "```\n- not a bullet\n```" in numbered


def test_an_employer_matches_a_job_by_whole_words() -> None:
    first, second = number_resume(RESUME).jobs

    assert first.employs("fernhill software")
    assert not first.employs("Fern")
    assert not second.employs("Fernhill Software")
    assert not first.employs(None)


def test_without_an_experience_section_each_heading_with_bullets_is_a_job() -> None:
    sources = number_resume("## Engineer, Acme\n- Did it\n## Education\nBSc\n")

    assert [job.heading for job in sources.jobs] == ["Engineer, Acme"]


def test_bullets_directly_under_experience_make_it_the_only_job() -> None:
    sources = number_resume("## Experience\n- Did it\n## Skills\n- SQL\n")

    assert [job.heading for job in sources.jobs] == ["Experience"]
    assert [b.job_id for b in sources.bullets] == ["J1", None]
