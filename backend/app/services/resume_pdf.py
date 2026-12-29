"""A resume as a PDF: Markdown to HTML, then printed by headless Chrome.

The look is the stylesheet `app/assets/resume.css`. Nothing is stored; the PDF is made from the
text as it is now, on each request.
"""

import html
import os
import re
import shutil
import signal
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from markdown import Markdown

from app.models import ReviewStatus
from app.repositories.resumes import ResumeRepository
from app.services.resume_review import TailoredResumeNotFound

STYLESHEET = Path(__file__).parent.parent / "assets" / "resume.css"
CHROME_SECONDS = 20

_MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
_CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


class NotPrintable(Exception):
    """A rejected resume has no PDF."""


class PdfFailed(Exception):
    """Chrome is missing, failed or took too long. The message is shown to the user."""


def resume_html(markdown: str) -> str:
    """The whole page to print. HTML in the text is shown as text."""
    converter = Markdown()
    converter.preprocessors.deregister("html_block")
    converter.inlinePatterns.deregister("html")
    body = _keep_hyphenated_words_whole(converter.convert(_with_blank_line_before_lists(markdown)))
    css = STYLESHEET.read_text(encoding="utf-8")
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n'
        # The page may load nothing, so text from a job page or a model cannot fetch or run.
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">\n"
        f"<title>{html.escape(_title(body))}</title>\n<style>\n{css}\n</style></head>\n"
        f"<body>\n{body}\n</body></html>\n"
    )


def _with_blank_line_before_lists(markdown: str) -> str:
    """CommonMark lets a list start right after a paragraph line; python-markdown does not."""
    lines = markdown.splitlines()
    fixed: list[str] = []
    for previous, line in zip(["", *lines], lines, strict=False):
        if line.startswith("- ") and previous.strip() and not previous.startswith("- "):
            fixed.append("")
        fixed.append(line)
    return "\n".join(fixed)


def _keep_hyphenated_words_whole(body: str) -> str:
    """Text extraction (what an applicant tracking system does) drops a hyphen at a line break."""
    parts = re.split(r"(<[^>]+>)", body)
    return "".join(
        part
        if part.startswith("<")
        else re.sub(r"\b(\w+(?:-\w+)+)\b", r'<span class="nb">\1</span>', part)
        for part in parts
    )


def _name(body: str) -> str:
    heading = re.search(r"<h1>(.*?)</h1>", body, re.DOTALL)
    return html.unescape(re.sub(r"<[^>]+>", "", heading[1])).strip() if heading else ""


def _title(body: str) -> str:
    name = _name(body)
    return f"{name} - Resume" if name else "Resume"


def file_name(markdown: str, *, draft: bool) -> str:
    """`Riley_Hartwell_Resume.pdf`, in plain ASCII so that every upload form takes it."""
    name = unicodedata.normalize("NFKD", _name(Markdown().convert(markdown)))
    words = re.findall(r"[A-Za-z0-9-]+", name.encode("ascii", "ignore").decode())
    return "_".join([*words, "Resume", *(["DRAFT"] if draft else [])]) + ".pdf"


def page_count(pdf: bytes) -> int | None:
    """The pages in a PDF as Chrome writes it, or None when they cannot be counted."""
    return len(re.findall(rb"/Type\s*/Page\b", pdf)) or None


class PdfPrinter(Protocol):
    def print(self, page: str) -> bytes: ...


class ChromePrinter:
    """Prints an HTML page with the Chrome on this machine. Raises PdfFailed."""

    def __init__(self, chrome_path: str = "", seconds: float = CHROME_SECONDS) -> None:
        self._chrome_path = chrome_path
        self._seconds = seconds

    def print(self, page: str) -> bytes:
        chrome = self._find()
        # Chrome may still be writing to its profile when it is stopped.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            source, target = Path(folder, "resume.html"), Path(folder, "resume.pdf")
            source.write_text(page, encoding="utf-8")
            self._run(
                [
                    chrome,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-first-run",
                    # A new profile would otherwise ask for the login keychain on macOS.
                    "--use-mock-keychain",
                    *(["--no-sandbox"] if os.geteuid() == 0 else []),
                    f"--user-data-dir={Path(folder, 'profile')}",
                    "--no-pdf-header-footer",
                    f"--print-to-pdf={target}",
                    source.as_uri(),
                ]
            )
            pdf = target.read_bytes() if target.exists() else b""
        if not pdf.startswith(b"%PDF"):
            raise PdfFailed("Chrome could not make the PDF. Try again.")
        return pdf

    def _find(self) -> str:
        if self._chrome_path:
            found = shutil.which(self._chrome_path)
            if found is None:
                raise PdfFailed("CHROME_PATH in .env does not point to a program.")
            return found
        for candidate in (_MAC_CHROME, *_CHROME_NAMES):
            if found := shutil.which(candidate):
                return found
        raise PdfFailed("Google Chrome was not found. Install it, or set CHROME_PATH in .env.")

    def _run(self, command: list[str]) -> None:
        # Its own process group, so that stopping it also stops the processes Chrome started.
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            process.wait(timeout=self._seconds)
        except subprocess.TimeoutExpired:
            raise PdfFailed("Chrome took too long to make the PDF. Try again.") from None
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()


@dataclass(frozen=True)
class ResumePdf:
    content: bytes
    file_name: str
    pages: int | None


class ResumePdfService:
    def __init__(self, resumes: ResumeRepository, printer: PdfPrinter) -> None:
        self._resumes = resumes
        self._printer = printer

    def make(self, resume_id: int) -> ResumePdf:
        """The PDF of a tailored resume that is a draft or approved."""
        resume = self._resumes.get_tailored(resume_id)
        if resume is None:
            raise TailoredResumeNotFound
        if resume.status is ReviewStatus.REJECTED:
            raise NotPrintable("a rejected resume has no PDF")
        text = resume.content_markdown
        content = self._printer.print(resume_html(text))
        name = file_name(text, draft=resume.status is ReviewStatus.DRAFT)
        return ResumePdf(content, name, page_count(content))
