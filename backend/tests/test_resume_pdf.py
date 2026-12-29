"""The resume PDF: the page that is printed, the file name, the page count, Chrome's failures and
the endpoint. Only the last test starts a real Chrome, and it is skipped where there is none."""

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai.sinks import DatabaseLogSink
from app.api.resumes import get_pdf_printer
from app.main import app
from app.services.resume_pdf import (
    STYLESHEET,
    ChromePrinter,
    PdfFailed,
    file_name,
    page_count,
    resume_html,
)
from tests.fakes import FakeAIClient
from tests.test_tailored_resumes_api import (
    APPLICATION,
    TAILORED,
    make_analysis,
    save_base,
    tailor,
    use_ai,
)

TWO_PAGES = (
    b"%PDF-1.4\n<</Type /Pages\n/Count 2>>\n<</Type /Page\n/Parent 1>>\n<</Type /Page /Parent 1>>"
)


class FakePrinter:
    def __init__(self) -> None:
        self.pages: list[str] = []
        self.error: PdfFailed | None = None

    def print(self, page: str) -> bytes:
        self.pages.append(page)
        if self.error:
            raise self.error
        return TWO_PAGES


# --- The page ----------------------------------------------------------------------------------


def test_the_page_has_the_stylesheet_and_the_name_as_its_title() -> None:
    page = resume_html("# Riley Hartwell\n\nPortland, OR")

    assert "<title>Riley Hartwell - Resume</title>" in page
    assert STYLESHEET.read_text() in page
    assert "<h1>Riley Hartwell</h1>" in page


def test_a_list_may_start_right_after_a_paragraph_line() -> None:
    page = resume_html("**Lumenfield**\n- Cut latency\n- Led a move")

    assert "<li>Cut latency</li>\n<li>Led a move</li>" in page


def test_a_hyphenated_word_is_kept_whole_but_a_link_address_is_left_alone() -> None:
    page = resume_html("A well-tested [site](https://my-site.example)")

    assert '<span class="nb">well-tested</span>' in page
    assert 'href="https://my-site.example"' in page


@pytest.mark.parametrize(
    "text", ["<script>alert(1)</script>", "Uses <script>alert(1)</script> inline"]
)
def test_html_in_the_resume_is_plain_text(text: str) -> None:
    page = resume_html(text)

    assert "<script" not in page
    assert "&lt;script&gt;" in page


def test_the_page_may_load_nothing() -> None:
    assert "default-src 'none'" in resume_html("![x](https://example.com/x.png)")


# --- The file name and the page count ------------------------------------------------------------


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        ("# Riley Hartwell\n", "Riley_Hartwell_Resume.pdf"),
        ("# **José** O'Neil-Smith\n", "Jose_O_Neil-Smith_Resume.pdf"),
        ('# a/../"b\n', "a_b_Resume.pdf"),
        ("No heading", "Resume.pdf"),
    ],
)
def test_the_file_is_named_after_the_first_heading(markdown: str, expected: str) -> None:
    assert file_name(markdown, draft=False) == expected


def test_the_file_name_of_a_draft_says_so() -> None:
    assert file_name("# Riley Hartwell", draft=True) == "Riley_Hartwell_Resume_DRAFT.pdf"


def test_pages_are_counted_without_the_page_tree() -> None:
    assert page_count(TWO_PAGES) == 2
    assert page_count(b"%PDF-1.7 something else") is None


# --- Chrome's failures ---------------------------------------------------------------------------


def program(folder: Path, body: str) -> str:
    path = folder / "chrome"
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)
    return str(path)


def test_a_missing_chrome_says_what_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.resume_pdf.shutil.which", lambda _: None)

    with pytest.raises(PdfFailed, match="Install it, or set CHROME_PATH"):
        ChromePrinter().print("x")
    with pytest.raises(PdfFailed, match="CHROME_PATH in .env"):
        ChromePrinter("/nowhere/chrome").print("x")


def test_a_chrome_that_writes_nothing_is_a_failure(tmp_path: Path) -> None:
    with pytest.raises(PdfFailed, match="could not make"):
        ChromePrinter(program(tmp_path, "exit 1")).print("x")


def test_a_chrome_that_hangs_is_stopped_with_its_children(tmp_path: Path) -> None:
    child = tmp_path / "child"
    chrome = program(tmp_path, f"sleep 30 & echo $! > {child}; wait")
    start = time.monotonic()

    with pytest.raises(PdfFailed, match="too long"):
        ChromePrinter(chrome, seconds=0.5).print("x")

    assert time.monotonic() - start < 5
    pid = int(child.read_text())
    for _ in range(50):
        if not _running(pid):
            return
        time.sleep(0.05)
    pytest.fail("the child process is still running")


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # In a container nothing may collect a stopped child, so it stays listed as a zombie.
    stat = Path(f"/proc/{pid}/stat")
    return not (stat.exists() and stat.read_text().rsplit(")", 1)[1].split()[0] == "Z")


# --- The endpoint --------------------------------------------------------------------------------


@pytest.fixture
def printer(client: TestClient) -> Iterator[FakePrinter]:
    fake = FakePrinter()
    app.dependency_overrides[get_pdf_printer] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_pdf_printer, None)


@pytest.fixture
def draft(client: TestClient, db_sink: DatabaseLogSink) -> dict:
    application_id = client.post("/applications", json=APPLICATION).json()["id"]
    make_analysis(client, db_sink, application_id, keywords=["postgresql"], decision="approve")
    save_base(client)
    use_ai(FakeAIClient(db_sink, output=TAILORED))
    return tailor(client, application_id)


def test_a_draft_downloads_with_its_saved_edits(
    client: TestClient, printer: FakePrinter, draft: dict
) -> None:
    client.patch(f"/resumes/{draft['id']}", json={"content_markdown": "# Riley Hartwell\n\nEdited"})

    response = client.get(f"/resumes/{draft['id']}/pdf")

    assert response.status_code == 200
    assert response.content == TWO_PAGES
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-page-count"] == "2"
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="Riley_Hartwell_Resume_DRAFT.pdf"'
    )
    assert "<p>Edited</p>" in printer.pages[0]


def test_an_approved_resume_downloads_without_the_draft_mark(
    client: TestClient, printer: FakePrinter, draft: dict
) -> None:
    client.post(f"/resumes/{draft['id']}/approve")

    response = client.get(f"/resumes/{draft['id']}/pdf")

    assert response.status_code == 200
    assert "DRAFT" not in response.headers["content-disposition"]


def test_a_rejected_resume_is_refused(
    client: TestClient, printer: FakePrinter, draft: dict
) -> None:
    client.post(f"/resumes/{draft['id']}/reject")

    assert client.get(f"/resumes/{draft['id']}/pdf").status_code == 409
    assert printer.pages == []


def test_an_unknown_id_and_the_base_resume_are_not_found(
    client: TestClient, printer: FakePrinter, draft: dict
) -> None:
    base_id = client.get("/resume").json()["id"]

    assert client.get(f"/resumes/{base_id}/pdf").status_code == 404
    assert client.get("/resumes/999999/pdf").status_code == 404


def test_a_chrome_failure_is_a_503_with_its_message(
    client: TestClient, printer: FakePrinter, draft: dict
) -> None:
    printer.error = PdfFailed("Chrome took too long to make the PDF. Try again.")

    response = client.get(f"/resumes/{draft['id']}/pdf")

    assert response.status_code == 503
    assert response.json()["detail"] == "Chrome took too long to make the PDF. Try again."


# --- A real Chrome -------------------------------------------------------------------------------


def _has_chrome() -> bool:
    try:
        ChromePrinter()._find()
    except PdfFailed:
        return False
    return True


@pytest.mark.skipif(not _has_chrome(), reason="Chrome is not installed")
def test_a_real_chrome_prints_the_page() -> None:
    short = "# Riley Hartwell\n\n<script>alert(1)</script>\n\n- One well-tested line"
    long = short + "\n- Another line" * 120

    assert page_count(ChromePrinter().print(resume_html(short))) == 1
    assert (page_count(ChromePrinter().print(resume_html(long))) or 0) > 1
