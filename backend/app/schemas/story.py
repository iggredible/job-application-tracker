from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator


class StoryWrite(BaseModel):
    """Only the text. Title and employer match a story to its Markdown file, so they are
    fixed."""

    model_config = ConfigDict(extra="forbid")

    text: str

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text cannot be blank")
        return value


class StoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    employer: str | None
    text: str
    created_at: datetime
