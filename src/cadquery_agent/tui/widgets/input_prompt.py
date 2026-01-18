"""Input prompt widget for user commands and modifications."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Button, Input, Static

from cadquery_agent.storage.history import get_history


class SendButton(Button):
    """Send button that is not focusable (Enter key submits instead)."""

    can_focus = False


class HistoryInput(Input):
    """Input widget with command history support."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._history = get_history()

    def _on_key(self, event) -> None:
        """Handle key events for history navigation."""
        if event.key == "up":
            # Navigate to previous command
            prev_cmd = self._history.previous(self.value)
            if prev_cmd is not None:
                self.value = prev_cmd
                self.cursor_position = len(self.value)
            event.prevent_default()
            event.stop()
        elif event.key == "down":
            # Navigate to next command
            next_cmd = self._history.next()
            if next_cmd is not None:
                self.value = next_cmd
                self.cursor_position = len(self.value)
            event.prevent_default()
            event.stop()
        else:
            super()._on_key(event)


class InputPrompt(Static):
    """Input prompt for entering modification requests."""

    # Only the input field inside should be focusable, not the container
    can_focus = False

    DEFAULT_CSS = """
    InputPrompt {
        height: auto;
        padding: 1;
        border-top: solid $primary;
    }

    InputPrompt:focus-within {
        border-top: solid $accent;
    }

    InputPrompt > .prompt-label {
        color: $text-muted;
        padding-bottom: 1;
    }

    InputPrompt > .input-row {
        height: 3;
    }

    InputPrompt > .input-row > Input {
        width: 1fr;
        border: solid $primary;
    }

    InputPrompt > .input-row > Input:focus {
        border: solid $accent;
    }

    InputPrompt > .input-row > Button {
        width: auto;
        min-width: 10;
        margin-left: 1;
    }
    """

    placeholder = reactive("Enter modification request...")
    disabled = reactive(False)

    class Submitted(Message):
        """Message sent when input is submitted."""

        def __init__(self, value: str) -> None:
            self.value = value
            super().__init__()

    def __init__(
        self,
        placeholder: str = "Enter modification request...",
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.placeholder = placeholder
        self._history = get_history()

    def compose(self) -> ComposeResult:
        """Compose the input prompt."""
        yield Static(
            "Type your modification request (or /help for commands):",
            classes="prompt-label",
        )
        with Horizontal(classes="input-row"):
            yield HistoryInput(
                placeholder=self.placeholder,
                id="prompt-input",
            )
            yield SendButton("Send", variant="primary", id="send-button")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle input submission."""
        if event.value.strip():
            # Add to history
            self._history.add(event.value.strip())
            self.post_message(self.Submitted(event.value.strip()))
            event.input.value = ""

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle send button press."""
        if event.button.id == "send-button":
            input_widget = self.query_one("#prompt-input", HistoryInput)
            if input_widget.value.strip():
                # Add to history
                self._history.add(input_widget.value.strip())
                self.post_message(self.Submitted(input_widget.value.strip()))
                input_widget.value = ""

    def watch_disabled(self, disabled: bool) -> None:
        """Update widget state when disabled changes."""
        try:
            self.query_one("#prompt-input", HistoryInput).disabled = disabled
            self.query_one("#send-button", SendButton).disabled = disabled
        except Exception:
            pass

    def focus_input(self) -> None:
        """Focus the input field."""
        self.query_one("#prompt-input", HistoryInput).focus()


class StatusBar(Static):
    """Status bar showing current state and iteration count."""

    can_focus = False

    DEFAULT_CSS = """
    StatusBar {
        height: 1;
        background: $surface;
        color: $text-muted;
        padding: 0 1;
    }

    StatusBar > .status-left {
        width: 1fr;
    }

    StatusBar > .status-center {
        width: auto;
        padding: 0 2;
    }

    StatusBar > .status-right {
        width: auto;
    }

    StatusBar > .status-center.history-mode {
        color: $warning;
    }
    """

    status = reactive("Ready")
    viewed_iteration = reactive(0)  # 1-based for display
    total_iterations = reactive(0)
    original_request = reactive("")
    is_viewing_history = reactive(False)

    def __init__(
        self,
        status: str = "Ready",
        viewed_iteration: int = 0,
        total_iterations: int = 0,
        original_request: str = "",
        is_viewing_history: bool = False,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.status = status
        self.viewed_iteration = viewed_iteration
        self.total_iterations = total_iterations
        self.original_request = original_request
        self.is_viewing_history = is_viewing_history

    def compose(self) -> ComposeResult:
        """Compose the status bar."""
        with Horizontal():
            yield Static(self._format_status(), classes="status-left", id="status-text")
            yield Static(
                self._format_nav_hint(),
                classes="status-center",
                id="nav-hint",
            )
            yield Static(
                self._format_iteration(),
                classes="status-right",
                id="iteration-text",
            )

    def _format_status(self) -> str:
        """Format the status text."""
        # Add loading indicator for active operations
        status = self.status
        if status not in ("Ready", "New project"):
            status = f"⏳ {status}"

        request_preview = self.original_request[:40]
        if len(self.original_request) > 40:
            request_preview += "..."
        if request_preview:
            return f"[{status}] {request_preview}"
        return f"[{status}]"

    def _format_iteration(self) -> str:
        """Format the iteration counter."""
        if self.total_iterations == 0:
            return "No iterations"
        return f"Iteration: {self.viewed_iteration}/{self.total_iterations}"

    def _format_nav_hint(self) -> str:
        """Format navigation hint."""
        if self.is_viewing_history:
            return "◀ ▶ navigate │ Ctrl+B rollback"
        elif self.total_iterations > 1:
            return "◀ ▶ history"
        return ""

    def _update_all(self) -> None:
        """Update all status bar elements."""
        try:
            self.query_one("#status-text", Static).update(self._format_status())
            self.query_one("#iteration-text", Static).update(self._format_iteration())
            nav_hint = self.query_one("#nav-hint", Static)
            nav_hint.update(self._format_nav_hint())
            if self.is_viewing_history:
                nav_hint.add_class("history-mode")
            else:
                nav_hint.remove_class("history-mode")
        except Exception:
            pass

    def watch_status(self, status: str) -> None:
        """Update status display."""
        self._update_all()

    def watch_viewed_iteration(self, iteration: int) -> None:
        """Update iteration display."""
        self._update_all()

    def watch_total_iterations(self, total: int) -> None:
        """Update iteration display."""
        self._update_all()

    def watch_original_request(self, request: str) -> None:
        """Update request preview."""
        self._update_all()

    def watch_is_viewing_history(self, viewing: bool) -> None:
        """Update history mode display."""
        self._update_all()
