"""Storage layer for notes. Kept in memory for the demo."""

from notes.models import Note


class InMemoryRepository:
    """Store notes in a dict keyed by note id."""

    def __init__(self) -> None:
        self._items: dict[str, Note] = {}

    def save(self, note: Note) -> Note:
        """Insert or replace one note."""
        self._items[note.id] = note
        return note

    def get(self, note_id: str) -> Note | None:
        """Return one note, or None when it does not exist."""
        return self._items.get(note_id)

    def list_all(self, include_archived: bool = False) -> list[Note]:
        """Return every note, oldest first."""
        notes = sorted(self._items.values(), key=lambda n: n.created_at)
        if include_archived:
            return notes
        return [note for note in notes if not note.archived]

    def delete(self, note_id: str) -> bool:
        """Remove one note. Return True when a note was removed."""
        return self._items.pop(note_id, None) is not None
