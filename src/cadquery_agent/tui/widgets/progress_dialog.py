"""Progress dialog for background tasks."""

import contextlib

from textual.app import ComposeResult
from textual.containers import Center, Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, Label, ProgressBar

from cadquery_agent.models import Project


class TimeoutDialog(ModalScreen[str]):
    """Dialog shown when execution times out, asking user to continue or cancel."""

    DEFAULT_CSS = """
    TimeoutDialog {
        align: right bottom;
        background: transparent;
        padding: 1 2;
    }

    TimeoutDialog > Vertical {
        width: 50;
        height: auto;
        max-height: 14;
        background: $surface;
        border: tall $warning;
        padding: 1 2;
    }

    TimeoutDialog #title {
        text-align: center;
        text-style: bold;
        width: 100%;
        margin-bottom: 1;
        color: $warning;
    }

    TimeoutDialog #message {
        text-align: center;
        width: 100%;
        margin-bottom: 1;
    }

    TimeoutDialog Horizontal {
        width: 100%;
        height: auto;
        align: center middle;
    }

    TimeoutDialog Button {
        margin: 0 1;
    }
    """

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(
        self,
        elapsed_seconds: float,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._elapsed_seconds = elapsed_seconds

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label("⏱ Execution Timeout", id="title")
            yield Label(
                f"Running for {self._elapsed_seconds:.0f}s",
                id="message",
            )
            with Horizontal():
                yield Button("Continue", id="continue", variant="primary")
                yield Button("Cancel", id="cancel", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press."""
        if event.button.id == "continue":
            self.dismiss("continue")
        else:
            self.dismiss("cancel")

    def action_cancel(self) -> None:
        """Handle escape key to cancel."""
        self.dismiss("cancel")


class EvaluationRetryDialog(ModalScreen[str]):
    """Dialog shown when evaluation fixes have failed, asking user to continue or give up."""

    DEFAULT_CSS = """
    EvaluationRetryDialog {
        align: right bottom;
        background: transparent;
        padding: 1 2;
    }

    EvaluationRetryDialog > Vertical {
        width: 55;
        height: auto;
        max-height: 18;
        background: $surface;
        border: tall $warning;
        padding: 1 2;
    }

    EvaluationRetryDialog #title {
        text-align: center;
        text-style: bold;
        width: 100%;
        margin-bottom: 1;
        color: $warning;
    }

    EvaluationRetryDialog #message {
        width: 100%;
        margin-bottom: 1;
    }

    EvaluationRetryDialog Horizontal {
        width: 100%;
        height: auto;
        align: center middle;
    }

    EvaluationRetryDialog Button {
        margin: 0 1;
    }
    """

    BINDINGS = [
        ("escape", "give_up", "Give Up"),
    ]

    def __init__(
        self,
        attempts: int,
        issues: list[str],
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._attempts = attempts
        self._issues = issues

    def compose(self) -> ComposeResult:
        issues_text = "\n".join(f"• {issue[:40]}..." if len(issue) > 40 else f"• {issue}"
                                for issue in self._issues[:3])
        if len(self._issues) > 3:
            issues_text += f"\n  ...+{len(self._issues) - 3} more"

        with Vertical():
            yield Label("⚠ Evaluation Fix Failed", id="title")
            yield Label(
                f"After {self._attempts} attempts:\n{issues_text}\n\nContinue?",
                id="message",
            )
            with Horizontal():
                yield Button("Keep Trying", id="continue", variant="primary")
                yield Button("Give Up", id="give_up", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press."""
        if event.button.id == "continue":
            self.dismiss("continue")
        else:
            self.dismiss("give_up")

    def action_give_up(self) -> None:
        """Handle escape key to give up."""
        self.dismiss("give_up")


class ProgressDialog(ModalScreen[bool]):
    """A modal dialog showing progress of a background task with cancel option."""

    DEFAULT_CSS = """
    ProgressDialog {
        align: right bottom;
        background: transparent;
        padding: 1 2;
    }

    ProgressDialog > Vertical {
        width: 45;
        height: auto;
        max-height: 12;
        background: $surface;
        border: tall $primary;
        padding: 1 2;
    }

    ProgressDialog #title {
        text-align: center;
        text-style: bold;
        width: 100%;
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
        with contextlib.suppress(Exception):
            self.query_one("#status", Label).update(status)

    def update_title(self, title: str) -> None:
        """Update the title."""
        self._title = title
        with contextlib.suppress(Exception):
            self.query_one("#title", Label).update(title)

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


class IterationExplorer(Widget):
    """Overlay widget for exploring iterations while viewing code/screenshots."""

    can_focus = True

    DEFAULT_CSS = """
    IterationExplorer {
        dock: bottom;
        layer: overlay;
        width: 100%;
        height: auto;
        background: $surface;
        border-top: tall $accent;
        padding: 1 2;
    }

    IterationExplorer Horizontal {
        width: 100%;
        height: auto;
        align: center middle;
    }

    IterationExplorer #iteration-info {
        width: 1fr;
        text-align: center;
        text-style: bold;
    }

    IterationExplorer #nav-hint {
        width: 1fr;
        text-align: center;
        color: $text-muted;
    }

    IterationExplorer Button {
        margin: 0 1;
    }

    IterationExplorer #rollback-btn {
        display: none;
    }

    IterationExplorer #rollback-btn.visible {
        display: block;
    }
    """

    BINDINGS = [
        ("left", "prev", "◀ Prev"),
        ("right", "next", "Next ▶"),
        ("escape", "close", "Close"),
        ("enter", "select", "Select"),
    ]

    class Closed(Message):
        """Sent when explorer is closed."""

        def __init__(self, result: str) -> None:
            self.result = result
            super().__init__()

    def __init__(
        self,
        project: Project,
        on_navigate: callable = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._project = project
        self._current_index = project.viewed_index
        self._initial_index = project.viewed_index
        self._on_navigate = on_navigate

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield Label("", id="iteration-info")
            yield Label("←/→ navigate", id="nav-hint")
            yield Button("Select", id="select-btn", variant="primary")
            yield Button("Rollback", id="rollback-btn", variant="warning")
            yield Button("Cancel", id="close-btn")

    def on_mount(self) -> None:
        """Update display on mount and focus self."""
        self._update_display()
        # Focus after mount completes to ensure widget is ready
        self.call_later(self.focus)

    def _format_iteration_info(self) -> str:
        """Format the iteration counter."""
        total = self._project.iteration_count
        if total == 0:
            return "No iterations"
        is_latest = self._current_index >= total - 1
        suffix = " (latest)" if is_latest else ""
        return f"◀  Iteration {self._current_index + 1} of {total}{suffix}  ▶"

    def _update_display(self) -> None:
        """Update the display and notify parent to refresh view."""
        with contextlib.suppress(Exception):
            self.query_one("#iteration-info", Label).update(self._format_iteration_info())

            # Show rollback button only when not at latest
            rollback_btn = self.query_one("#rollback-btn", Button)
            is_latest = self._current_index >= self._project.iteration_count - 1
            if is_latest:
                rollback_btn.remove_class("visible")
            else:
                rollback_btn.add_class("visible")

        # Notify parent to update the main view
        if self._on_navigate:
            self._on_navigate(self._current_index)

    def action_prev(self) -> None:
        """Go to previous iteration."""
        if self._current_index > 0:
            self._current_index -= 1
            self._update_display()

    def action_next(self) -> None:
        """Go to next iteration."""
        if self._current_index < self._project.iteration_count - 1:
            self._current_index += 1
            self._update_display()

    def action_close(self) -> None:
        """Close and revert to initial position."""
        self.post_message(self.Closed(f"cancel:{self._initial_index}"))
        self.remove()

    def action_select(self) -> None:
        """Select current iteration."""
        self.post_message(self.Closed(f"select:{self._current_index}"))
        self.remove()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button presses."""
        if event.button.id == "close-btn":
            self.post_message(self.Closed(f"cancel:{self._initial_index}"))
            self.remove()
        elif event.button.id == "select-btn":
            self.post_message(self.Closed(f"select:{self._current_index}"))
            self.remove()
        elif event.button.id == "rollback-btn":
            self.post_message(self.Closed(f"rollback:{self._current_index}"))
            self.remove()
