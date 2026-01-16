"""Input prompt widget for user commands and modifications."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Button, Input, Static


class InputPrompt(Static):
    """Input prompt for entering modification requests."""

    DEFAULT_CSS = """
    InputPrompt {
        height: auto;
        padding: 1;
        border-top: solid $primary;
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

    def compose(self) -> ComposeResult:
        """Compose the input prompt."""
        yield Static(
            "Type your modification request (or /help for commands):",
            classes="prompt-label",
        )
        with Horizontal(classes="input-row"):
            yield Input(
                placeholder=self.placeholder,
                id="prompt-input",
            )
            yield Button("Send", variant="primary", id="send-button")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle input submission."""
        if event.value.strip():
            self.post_message(self.Submitted(event.value.strip()))
            event.input.value = ""

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle send button press."""
        if event.button.id == "send-button":
            input_widget = self.query_one("#prompt-input", Input)
            if input_widget.value.strip():
                self.post_message(self.Submitted(input_widget.value.strip()))
                input_widget.value = ""

    def watch_disabled(self, disabled: bool) -> None:
        """Update widget state when disabled changes."""
        try:
            self.query_one("#prompt-input", Input).disabled = disabled
            self.query_one("#send-button", Button).disabled = disabled
        except Exception:
            pass

    def focus_input(self) -> None:
        """Focus the input field."""
        self.query_one("#prompt-input", Input).focus()


class StatusBar(Static):
    """Status bar showing current state and iteration count."""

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

    StatusBar > .status-right {
        width: auto;
    }
    """

    status = reactive("Ready")
    iteration = reactive(0)
    original_request = reactive("")

    def __init__(
        self,
        status: str = "Ready",
        iteration: int = 0,
        original_request: str = "",
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.status = status
        self.iteration = iteration
        self.original_request = original_request

    def compose(self) -> ComposeResult:
        """Compose the status bar."""
        with Horizontal():
            yield Static(self._format_status(), classes="status-left", id="status-text")
            yield Static(
                self._format_iteration(),
                classes="status-right",
                id="iteration-text",
            )

    def _format_status(self) -> str:
        """Format the status text."""
        request_preview = self.original_request[:50]
        if len(self.original_request) > 50:
            request_preview += "..."
        if request_preview:
            return f"[{self.status}] {request_preview}"
        return f"[{self.status}]"

    def _format_iteration(self) -> str:
        """Format the iteration counter."""
        return f"Iteration: {self.iteration}"

    def watch_status(self, status: str) -> None:
        """Update status display."""
        try:
            self.query_one("#status-text", Static).update(self._format_status())
        except Exception:
            pass

    def watch_iteration(self, iteration: int) -> None:
        """Update iteration display."""
        try:
            self.query_one("#iteration-text", Static).update(self._format_iteration())
        except Exception:
            pass

    def watch_original_request(self, request: str) -> None:
        """Update request preview."""
        try:
            self.query_one("#status-text", Static).update(self._format_status())
        except Exception:
            pass
