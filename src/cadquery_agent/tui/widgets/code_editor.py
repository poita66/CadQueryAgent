"""Code editor widget for displaying and editing CadQuery code."""

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static, TextArea


class CodeDisplay(Static):
    """Read-only code display with syntax highlighting."""

    can_focus = False

    DEFAULT_CSS = """
    CodeDisplay {
        background: $surface;
        color: $text;
        padding: 1;
    }
    """

    def __init__(
        self,
        code: str = "",
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._code = code
        self._render_code(code)

    def _render_code(self, code: str) -> None:
        """Render code with line numbers."""
        if not code:
            self.update("[dim]No code yet[/dim]")
            return
        lines = code.split("\n")
        numbered_lines = [f"{i + 1:3d} │ {line}" for i, line in enumerate(lines)]
        self.update("\n".join(numbered_lines))

    def set_code(self, code: str) -> None:
        """Set the code to display."""
        self._code = code
        self._render_code(code)
        self.refresh()


class CodeEditor(TextArea):
    """Editable code editor widget."""

    DEFAULT_CSS = """
    CodeEditor {
        background: $surface;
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


class ErrorDisplay(Static):
    """Display for CadQuery execution errors."""

    can_focus = False

    DEFAULT_CSS = """
    ErrorDisplay {
        background: $error-darken-2;
        color: $text;
        padding: 1;
        margin-top: 1;
        border: solid $error;
        display: none;
    }

    ErrorDisplay.visible {
        display: block;
    }
    """

    def set_error(self, error: str | None) -> None:
        """Set or clear the error message."""
        if error:
            self.update(f"[bold red]Error:[/bold red]\n{error}")
            self.add_class("visible")
        else:
            self.update("")
            self.remove_class("visible")


class CodePanel(VerticalScroll):
    """Panel containing code display with header and error display."""

    # Don't allow focus on the panel itself - only the editor inside should be focusable
    can_focus = False

    DEFAULT_CSS = """
    CodePanel {
        border: solid $primary;
    }

    CodePanel:focus-within {
        border: solid $accent;
    }

    CodePanel > .code-header {
        background: $primary;
        color: $text;
        text-style: bold;
        padding: 0 1;
        height: 1;
    }

    CodePanel:focus-within > .code-header {
        background: $accent;
    }

    CodePanel.editing > .code-header {
        background: $accent;
    }
    """

    def __init__(
        self,
        code: str = "",
        editable: bool = False,
        error: str | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._code = code
        self._editable = editable
        self._error = error

    def compose(self) -> ComposeResult:
        """Compose the code panel."""
        yield Static("CadQuery Code", classes="code-header")
        if self._editable:
            yield CodeEditor(self._code, id="code-editor")
        else:
            yield CodeDisplay(self._code, id="code-display")
        yield ErrorDisplay(id="error-display")

    def on_mount(self) -> None:
        """Initialize error display on mount."""
        if self._error:
            self.set_error(self._error)

    @property
    def editable(self) -> bool:
        """Get current editable state."""
        return self._editable

    @editable.setter
    def editable(self, value: bool) -> None:
        """Set editable state and swap widgets."""
        if value == self._editable:
            return
        self._editable = value
        self._swap_editor_widget()

    def _swap_editor_widget(self) -> None:
        """Swap between CodeDisplay and CodeEditor."""
        # Get current code before removing widget
        self._code = self.get_code()

        # Update header style
        try:
            header = self.query_one(".code-header", Static)
            if self._editable:
                header.update("CadQuery Code [Edit Mode]")
                self.add_class("editing")
            else:
                header.update("CadQuery Code")
                self.remove_class("editing")
        except Exception:
            pass

        # Remove current editor/display widget
        try:
            if self._editable:
                # Was display, now editor - remove display
                old_widget = self.query_one("#code-display", CodeDisplay)
            else:
                # Was editor, now display - remove editor
                old_widget = self.query_one("#code-editor", CodeEditor)
            old_widget.remove()
        except Exception:
            pass

        # Mount new widget after header
        try:
            header = self.query_one(".code-header", Static)
            if self._editable:
                new_widget = CodeEditor(self._code, id="code-editor")
            else:
                new_widget = CodeDisplay(self._code, id="code-display")
            self.mount(new_widget, after=header)
            # Focus the editor if we switched to edit mode
            if self._editable:
                new_widget.focus()
        except Exception:
            pass

    def set_code(self, code: str) -> None:
        """Update the displayed code."""
        self._code = code
        try:
            if self._editable:
                editor = self.query_one("#code-editor", CodeEditor)
                editor.text = code
            else:
                display = self.query_one("#code-display", CodeDisplay)
                display.set_code(code)
        except Exception:
            pass  # Widget not yet composed

    def set_error(self, error: str | None) -> None:
        """Set or clear the error message."""
        self._error = error
        try:
            error_display = self.query_one("#error-display", ErrorDisplay)
            error_display.set_error(error)
        except Exception:
            pass  # Widget not yet composed

    def get_code(self) -> str:
        """Get the current code from the panel."""
        if self._editable:
            try:
                return self.query_one("#code-editor", CodeEditor).text
            except Exception:
                return self._code
        return self._code
