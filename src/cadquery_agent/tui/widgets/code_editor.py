"""Code editor widget for displaying and editing CadQuery code."""

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.reactive import reactive
from textual.widgets import Static, TextArea


class CodeDisplay(Static):
    """Read-only code display with syntax highlighting."""

    DEFAULT_CSS = """
    CodeDisplay {
        background: $surface;
        color: $text;
        padding: 1;
        border: solid $primary;
        height: 100%;
    }
    """

    code = reactive("")

    def __init__(
        self,
        code: str = "",
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.code = code

    def watch_code(self, code: str) -> None:
        """Update display when code changes."""
        # Add line numbers
        lines = code.split("\n")
        numbered_lines = [
            f"{i+1:3d} | {line}"
            for i, line in enumerate(lines)
        ]
        self.update("\n".join(numbered_lines))


class CodeEditor(TextArea):
    """Editable code editor widget."""

    DEFAULT_CSS = """
    CodeEditor {
        background: $surface;
        height: 100%;
        border: solid $primary;
    }

    CodeEditor:focus {
        border: solid $accent;
    }
    """

    def __init__(
        self,
        text: str = "",
        *,
        language: str = "python",
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(
            text,
            language=language,
            name=name,
            id=id,
            classes=classes,
        )
        self.show_line_numbers = True


class CodePanel(VerticalScroll):
    """Panel containing code display with header."""

    DEFAULT_CSS = """
    CodePanel {
        height: 100%;
        border: solid $primary;
    }

    CodePanel > .code-header {
        background: $primary;
        color: $text;
        text-style: bold;
        padding: 0 1;
        height: 1;
    }
    """

    code = reactive("", init=False)
    editable = reactive(False, init=False)

    def __init__(
        self,
        code: str = "",
        editable: bool = False,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._initial_code = code
        self._initial_editable = editable

    def compose(self) -> ComposeResult:
        """Compose the code panel."""
        yield Static("CadQuery Code", classes="code-header")
        if self._initial_editable:
            yield CodeEditor(self._initial_code, id="code-editor")
        else:
            yield CodeDisplay(self._initial_code, id="code-display")

    def on_mount(self) -> None:
        """Set reactive values after mounting."""
        self.code = self._initial_code
        self.editable = self._initial_editable

    def watch_code(self, code: str) -> None:
        """Update the code display/editor when code changes."""
        if not self.is_mounted:
            return
        try:
            if self.editable:
                editor = self.query_one("#code-editor", CodeEditor)
                editor.text = code
            else:
                display = self.query_one("#code-display", CodeDisplay)
                display.code = code
        except Exception:
            pass  # Widget not yet composed

    def get_code(self) -> str:
        """Get the current code from the panel."""
        if self.editable:
            try:
                return self.query_one("#code-editor", CodeEditor).text
            except Exception:
                return self._initial_code
        return self.code
