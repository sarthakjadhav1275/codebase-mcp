"""Business logic for creating, finding and archiving notes."""

from notes.models import Note, NoteSummary
from notes.repository import InMemoryRepository
from notes.utils import slugify, truncate


class NoteService:
    """Use cases that the API layer calls."""

    def __init__(self, repository: InMemoryRepository) -> None:
        self.repository = repository

    def create_note(self, title: str, body: str, author: str, tags: list[str]) -> Note:
        """Build a note, clean the tags and store it."""
        note = Note(
            id=slugify(title),
            title=title.strip(),
            body=body,
            author=author,
            tags=[tag.lower() for tag in tags],
        )
        return self.repository.save(note)

    def search_notes(self, query: str) -> list[NoteSummary]:
        """Find notes whose title or body contains the query text."""
        needle = query.lower()
        hits = [
            note
            for note in self.repository.list_all()
            if needle in note.title.lower() or needle in note.body.lower()
        ]
        return [
            NoteSummary(id=note.id, title=truncate(note.title, 40), tag_count=len(note.tags))
            for note in hits
        ]

    def archive_note(self, note_id: str) -> bool:
        """Mark a note as archived so it leaves the default list."""
        note = self.repository.get(note_id)
        if note is None:
            return False
        note.archived = True
        self.repository.save(note)
        return True
