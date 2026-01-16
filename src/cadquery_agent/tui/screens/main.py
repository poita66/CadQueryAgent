"""Main TUI screen for the CadQuery Agent."""

from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Footer, Header

from cadquery_agent.models import Project
from cadquery_agent.tui.widgets import (
    CodePanel,
    InputPrompt,
    ScreenshotPanel,
    StatusBar,
)


class MainScreen(Screen):
    """Main application screen with code, screenshots, and input."""

    DEFAULT_CSS = """
    #status-bar {
        dock: bottom;
        height: 1;
    }

    #input-prompt {
        dock: bottom;
        height: auto;
    }

    .main-content {
        width: 100%;
        height: 100%;
    }

    #code-panel {
        width: 1fr;
    }

    #screenshot-panel {
        width: 1fr;
    }
    """

    BINDINGS = [
        ("ctrl+r", "regenerate", "Regenerate"),
        ("ctrl+e", "toggle_edit", "Edit Code"),
        ("ctrl+s", "save", "Save"),
        ("ctrl+x", "export", "Export"),
        ("ctrl+n", "new_project", "New"),
        ("ctrl+q", "quit", "Quit"),
        ("f1", "help", "Help"),
    ]

    def __init__(
        self,
        project: Project | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.project = project or Project()
        self._edit_mode = False

    def compose(self) -> ComposeResult:
        """Compose the main screen layout."""
        yield Header(show_clock=True)

        with Horizontal(classes="main-content"):
            yield CodePanel(
                code=self.project.current_code,
                editable=self._edit_mode,
                id="code-panel",
            )
            yield ScreenshotPanel(
                screenshots=dict(self.project.latest_screenshots),
                id="screenshot-panel",
            )

        yield StatusBar(
            status="Ready",
            iteration=self.project.iteration_count,
            original_request=self.project.original_request,
            id="status-bar",
        )

        yield InputPrompt(id="input-prompt")
        yield Footer()

    def on_mount(self) -> None:
        """Focus input when screen mounts."""
        self.query_one("#input-prompt", InputPrompt).focus_input()

    def update_project(self, project: Project) -> None:
        """Update the displayed project."""
        self.project = project

        # Update code panel
        try:
            code_panel = self.query_one("#code-panel", CodePanel)
            code_panel.set_code(project.current_code)
        except Exception as e:
            self.app.notify(f"Code panel error: {e}", severity="error")

        # Update screenshots
        try:
            screenshot_panel = self.query_one("#screenshot-panel", ScreenshotPanel)
            screenshot_panel.update_screenshots(dict(project.latest_screenshots))
        except Exception as e:
            self.app.notify(f"Screenshot panel error: {e}", severity="error")

        # Update status bar
        try:
            status_bar = self.query_one("#status-bar", StatusBar)
            status_bar.iteration = project.iteration_count
            status_bar.original_request = project.original_request
        except Exception:
            pass

        # Force refresh the screen
        self.refresh()

    def set_status(self, status: str) -> None:
        """Update the status bar message."""
        self.query_one("#status-bar", StatusBar).status = status

    def set_loading(self, loading: bool) -> None:
        """Enable/disable loading state."""
        self.query_one("#input-prompt", InputPrompt).disabled = loading
        if loading:
            self.set_status("Generating...")
        else:
            self.set_status("Ready")

    def action_toggle_edit(self) -> None:
        """Toggle code edit mode."""
        self._edit_mode = not self._edit_mode
        # Remount code panel with new edit state
        code_panel = self.query_one("#code-panel", CodePanel)
        code_panel.editable = self._edit_mode
        code_panel.refresh()

    def action_help(self) -> None:
        """Show help screen."""
        self.app.push_screen("help")

    def action_new_project(self) -> None:
        """Start a new project."""
        self.project = Project()
        self.update_project(self.project)
        self.set_status("New project")

    def action_regenerate(self) -> None:
        """Regenerate current design."""
        self.app.post_message_to_app("regenerate")

    def action_save(self) -> None:
        """Save current project."""
        self.app.post_message_to_app("save")

    def action_export(self) -> None:
        """Show export screen."""
        self.app.push_screen("export")
