"""Data objects for the notes service."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Note:
    """A single note owned by one author."""

    id: str
    title: str
    body: str
    author: str
    tags: list[str] = field(default_factory=list)
    archived: bool = False
    created_at: datetime = field(default_factory=datetime.utcnow)

    def is_empty(self) -> bool:
        """Return True when the note has no body text."""
        return not self.body.strip()


@dataclass
class NoteSummary:
    """Short form of a note, used by list endpoints."""

    id: str
    title: str
    tag_count: int
