"""Command history management with persistence."""

from pathlib import Path


class CommandHistory:
    """Manages command history with file persistence."""

    def __init__(
        self,
        history_file: Path | None = None,
        max_entries: int = 1000,
    ) -> None:
        self._history_file = history_file or (
            Path.home() / ".cadquery-agent" / "history.txt"
        )
        self._max_entries = max_entries
        self._history: list[str] = []
        self._position: int = -1  # -1 means at the end (new entry)
        self._current_input: str = ""  # Store current input when navigating
        self._load()

    def _load(self) -> None:
        """Load history from file."""
        if self._history_file.exists():
            try:
                lines = self._history_file.read_text().strip().split("\n")
                self._history = [line for line in lines if line.strip()]
                # Limit to max entries
                if len(self._history) > self._max_entries:
                    self._history = self._history[-self._max_entries:]
            except Exception:
                self._history = []
        self._position = len(self._history)

    def _save(self) -> None:
        """Save history to file."""
        try:
            self._history_file.parent.mkdir(parents=True, exist_ok=True)
            # Limit entries before saving
            entries = self._history[-self._max_entries:]
            self._history_file.write_text("\n".join(entries) + "\n")
        except Exception:
            pass  # Silently fail if we can't save

    def add(self, command: str) -> None:
        """Add a command to history."""
        command = command.strip()
        if not command:
            return
        # Don't add duplicates of the last entry
        if self._history and self._history[-1] == command:
            self._reset_position()
            return
        self._history.append(command)
        self._save()
        self._reset_position()

    def _reset_position(self) -> None:
        """Reset position to end of history."""
        self._position = len(self._history)
        self._current_input = ""

    def previous(self, current_input: str = "") -> str | None:
        """Get previous command in history. Returns None if at beginning."""
        if not self._history:
            return None

        # Save current input when starting to navigate
        if self._position == len(self._history):
            self._current_input = current_input

        if self._position > 0:
            self._position -= 1
            return self._history[self._position]
        return None  # Already at beginning

    def next(self) -> str | None:
        """Get next command in history. Returns current input if at end."""
        if self._position < len(self._history) - 1:
            self._position += 1
            return self._history[self._position]
        elif self._position == len(self._history) - 1:
            # Move past the end, return to current input
            self._position = len(self._history)
            return self._current_input
        return None  # Already past end

    def reset(self) -> None:
        """Reset navigation position to end."""
        self._reset_position()

    @property
    def is_at_end(self) -> bool:
        """Check if at end of history (new entry position)."""
        return self._position >= len(self._history)

    def __len__(self) -> int:
        """Return number of history entries."""
        return len(self._history)


# Global history instance
_history: CommandHistory | None = None


def get_history() -> CommandHistory:
    """Get the global command history instance."""
    global _history
    if _history is None:
        _history = CommandHistory()
    return _history
