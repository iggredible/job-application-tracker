"""Storybank rules: what a story is in Markdown, loading new ones, and saving an edit.

A story is matched to its row by title and employer. Loading only ever inserts. A stored
story's text changes only through `StoryService.save_text()`, when the user saves it.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.embeddings import EmbeddingClient
from app.models import Story
from app.repositories.stories import StoryRepository

HEADING = re.compile(r"^##[ \t]+(.*\S)[ \t]*$")
EMPLOYER = re.compile(r"^Employer:[ \t]*(.*?)[ \t]*$")
FENCE = re.compile(r"^(```|~~~)")


class StoryError(Exception):
    """A story cannot be loaded or saved. The message is for the user."""


class StoryNotFound(Exception):
    """No story has this id."""


@dataclass(frozen=True)
class ParsedStory:
    title: str
    employer: str | None
    text: str

    @property
    def label(self) -> str:
        return f"{self.title} ({self.employer})" if self.employer else self.title


def parse_stories(markdown: str) -> list[ParsedStory]:
    """Each `## ` heading starts a story. Anything before the first one is ignored, and a
    heading inside a code block is text."""
    sections: list[tuple[str, list[str]]] = []
    fenced = False
    for line in markdown.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else HEADING.match(line)
        if heading:
            sections.append((heading.group(1), []))
        elif sections:
            sections[-1][1].append(line)

    stories = []
    for title, lines in sections:
        employer = None
        for position, line in enumerate(lines):
            match = EMPLOYER.match(line)
            if match:
                employer = match.group(1) or None
                del lines[position]
                break
        text = _clean("\n".join(lines))
        if not text:
            raise StoryError(f"The story '{title}' has no text.")
        stories.append(ParsedStory(title, employer, text))
    return stories


def _clean(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def content_hash(title: str, employer: str | None, text: str) -> str:
    return hashlib.sha256(json.dumps([title, employer, text]).encode()).hexdigest()


def embedding_input(title: str, employer: str | None, text: str) -> str:
    header = [title] + ([f"Employer: {employer}"] if employer else [])
    return "\n".join(header) + f"\n\n{text}"


@dataclass(frozen=True)
class LoadReport:
    inserted: list[str]
    unchanged: list[str]
    differing: list[str]  # stored with other text, and left as they are


class StoryService:
    def __init__(self, repository: StoryRepository) -> None:
        self._repository = repository

    def list_all(self) -> list[Story]:
        return self._repository.list_all()

    def load(self, parsed: Sequence[ParsedStory], embedder: EmbeddingClient) -> LoadReport:
        """Insert the stories that are not stored yet, embedded in one request. The request
        comes first, so a failure saves nothing and loading again is safe."""
        stored = {(s.title, s.employer): s.content_hash for s in self._repository.list_all()}
        new: list[ParsedStory] = []
        unchanged: list[str] = []
        differing: list[str] = []
        seen: set[tuple[str, str | None]] = set()
        for story in parsed:
            key = (story.title, story.employer)
            if key in seen:
                raise StoryError(f"Two stories are called '{story.label}'. Rename one.")
            seen.add(key)
            if key not in stored:
                new.append(story)
            elif stored[key] == content_hash(story.title, story.employer, story.text):
                unchanged.append(story.label)
            else:
                differing.append(story.label)

        if new:
            result = embedder.embed(
                [embedding_input(s.title, s.employer, s.text) for s in new], input_type="document"
            )
            for story, vector in zip(new, result.vectors, strict=True):
                self._repository.add(
                    Story(
                        title=story.title,
                        employer=story.employer,
                        text=story.text,
                        content_hash=content_hash(story.title, story.employer, story.text),
                        embedding=vector,
                        embedding_model=result.model,
                    )
                )
            self._repository.commit()
        return LoadReport([s.label for s in new], unchanged, differing)

    def save_text(self, story_id: int, text: str, embedder: EmbeddingClient) -> Story:
        """Replace one story's text and embedding. The embedding is made first, so a failure
        leaves the row as it was. Unchanged text makes no request."""
        story = self._repository.get(story_id)
        if story is None:
            raise StoryNotFound
        text = _clean(text)
        if not text:
            raise StoryError("A story cannot be empty.")
        if text == story.text and story.embedding is not None:
            return story
        result = embedder.embed(
            [embedding_input(story.title, story.employer, text)], input_type="document"
        )
        self._repository.set_text(story, text, content_hash(story.title, story.employer, text))
        self._repository.set_embedding(story, result.vectors[0], result.model)
        self._repository.commit()
        return story
