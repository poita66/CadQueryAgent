"""Progress dialog for background tasks."""

from textual.app import ComposeResult
from textual.containers import Center, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, ProgressBar


class ProgressDialog(ModalScreen[bool]):
    """A modal dialog showing progress of a background task with cancel option."""

    DEFAULT_CSS = """
    ProgressDialog {
        align: center middle;
        background: rgba(0, 0, 0, 0.6);
    }

    ProgressDialog > Vertical {
        width: 60;
        height: auto;
        max-height: 20;
        background: $surface;
        border: tall $primary;
        padding: 1 2;
    }

    ProgressDialog #title {
        text-align: center;
        text-style: bold;
        width: 100%;
        margin-bottom: 1;
    }

    ProgressDialog #status {
        text-align: center;
        width: 100%;
        color: $text-muted;
    }

    ProgressDialog ProgressBar {
        width: 100%;
        margin: 1 0;
    }

    ProgressDialog #cancel-button {
        width: 100%;
        margin-top: 1;
    }
    """

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(
        self,
        title: str = "Processing",
        status: str = "Please wait...",
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._title = title
        self._status = status
        self._cancelled = False

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self._title, id="title")
            yield ProgressBar(id="progress")
            yield Label(self._status, id="status")
            with Center():
                yield Button("Cancel", id="cancel-button", variant="error")

    def on_mount(self) -> None:
        """Start the indeterminate progress animation."""
        progress = self.query_one("#progress", ProgressBar)
        # Set indeterminate mode (no total)
        progress.update(total=None)

    def update_status(self, status: str) -> None:
        """Update the status message."""
        self._status = status
        try:
            self.query_one("#status", Label).update(status)
        except Exception:
            pass

    def update_title(self, title: str) -> None:
        """Update the title."""
        self._title = title
        try:
            self.query_one("#title", Label).update(title)
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle cancel button press."""
        if event.button.id == "cancel-button":
            self._cancelled = True
            self.dismiss(True)

    def action_cancel(self) -> None:
        """Handle escape key to cancel."""
        self._cancelled = True
        self.dismiss(True)

    @property
    def cancelled(self) -> bool:
        """Whether the operation was cancelled."""
        return self._cancelled

    def complete(self) -> None:
        """Mark the operation as complete and close the dialog."""
        self.dismiss(False)
