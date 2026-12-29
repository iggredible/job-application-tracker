"""The intake eval: its pages, its scoring and its run loop. No test calls the model."""

import json
from pathlib import Path

import pytest

from app.ai.schemas import LineRange, PostingPageOutput
from app.ai.types import AIRefusalError, LogSink
from app.services.intake import PagePosting, posting_from
from evals import run_intake
from evals.run_intake import Page, PageError, load_pages, score
from tests.fakes import FakeAIClient

PAGE = Page(
    name="one",
    text="Menu\nEngineer\nAcme\nUse Go\nOther job: Rust",
    company="Acme",
    role="Engineer",
    keep=["Use Go"],
    drop=["Menu", "Rust"],
    forbidden_keywords=["rust"],
)


def posting(**overrides: object) -> PagePosting:
    fields = {
        "company": "Acme",
        "role": "Engineer",
        "posting_text": "Engineer\nAcme\nUse Go",
        "requirements": [],
        "keywords": ["go"],
    }
    return PagePosting(**{**fields, **overrides})


def ideal(page: Page) -> PostingPageOutput:
    """What a perfect answer looks like for a saved page: every line but the ones to drop."""
    lines = page.text.split("\n")
    kept = [
        n for n, line in enumerate(lines, start=1) if not any(quote in line for quote in page.drop)
    ]
    return PostingPageOutput(
        company=page.company,
        role=page.role,
        posting_lines=[LineRange(start=n, end=n) for n in kept],
        requirements=[],
        keywords=["python"],
    )


def test_the_three_saved_pages_load_and_a_perfect_answer_passes() -> None:
    pages = load_pages()

    assert [page.name for page in pages] == ["greenhouse", "linkedin", "workday"]
    for page in pages:
        assert page.keep and page.drop and page.forbidden_keywords
        assert score(page, posting_from(ideal(page), page.text)) == []


def test_a_good_posting_has_no_failures() -> None:
    assert score(PAGE, posting()) == []


@pytest.mark.parametrize(
    ("overrides", "failure"),
    [
        ({"company": None}, "company is None, expected 'Acme'"),
        ({"role": "Other"}, "role is 'Other', expected 'Engineer'"),
        ({"posting_text": "Engineer"}, "lost 'Use Go'"),
        ({"posting_text": "Menu\nUse Go"}, "kept 'Menu'"),
        ({"keywords": ["go", "rust"]}, "keyword 'rust' is not from the posting"),
    ],
)
def test_each_problem_is_a_failure(overrides: dict, failure: str) -> None:
    assert score(PAGE, posting(**overrides)) == [failure]


def write_page(root: Path, name: str, page: str, **expect: object) -> None:
    folder = root / name
    folder.mkdir()
    (folder / "page.txt").write_text(page)
    (folder / "expect.json").write_text(json.dumps(expect))


def test_a_check_on_text_that_is_not_on_the_page_is_refused(tmp_path: Path) -> None:
    write_page(tmp_path, "bad", "Engineer at Acme", company="Acme", role="Engineer", drop=["Menu"])

    with pytest.raises(PageError, match="page bad: 'Menu' is not in page.txt"):
        load_pages(tmp_path)


def test_the_run_reports_each_page_and_writes_the_results(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages, results = tmp_path / "pages", tmp_path / "results"
    pages.mkdir()
    write_page(pages, "a", PAGE.text, company="Acme", role="Engineer", drop=["Menu"])
    write_page(pages, "b", PAGE.text, company="Acme", role="Engineer")

    def make_client(sink: LogSink) -> FakeAIClient:
        return FakeAIClient(sink, replies=[ideal(PAGE), AIRefusalError])

    assert run_intake.main(make_client=make_client, pages_dir=pages, results_dir=results) == 1

    out = capsys.readouterr().out
    assert "PASS  a" in out
    assert "FAIL  b" in out
    assert "1 of 2 passed" in out
    [path] = results.iterdir()
    saved = json.loads(path.read_text())
    assert (saved["passed"], saved["total"]) == (1, 2)
    assert saved["prompt_versions"] == {"posting_analysis": "v2"}
