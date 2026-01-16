"""Main TUI screen for the CadQuery Agent."""

from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, Static

from cadquery_agent.models import Project, ViewType
from cadquery_agent.tui.widgets import (
    CodePanel,
    InputPrompt,
    ScreenshotPanel,
    StatusBar,
)


class MainScreen(Screen):
    """Main application screen with code, screenshots, and input."""

    DEFAULT_CSS = """
    MainScreen {
        layout: grid;
        grid-size: 1;
        grid-rows: auto 1fr auto auto;
    }

    .main-content {
        height: 100%;
    }

    .left-panel {
        width: 1fr;
        height: 100%;
    }

    .right-panel {
        width: 1fr;
        height: 100%;
    }

    .info-panel {
        height: auto;
        max-height: 5;
        padding: 0 1;
        border: solid $surface-lighten-1;
    }

    .info-panel .label {
        color: $text-muted;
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
            with Vertical(classes="left-panel"):
                yield CodePanel(
                    code=self.project.current_code,
                    editable=self._edit_mode,
                    id="code-panel",
                )

            with Vertical(classes="right-panel"):
                yield ScreenshotPanel(
                    screenshots=dict(self.project.latest_screenshots),
                    id="screenshot-panel",
                )
                with Container(classes="info-panel"):
                    yield Static("Original request:", classes="label")
                    yield Static(
                        self.project.original_request or "(No request yet)",
                        id="request-display",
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
        code_panel = self.query_one("#code-panel", CodePanel)
        code_panel.code = project.current_code

        # Update screenshots
        screenshot_panel = self.query_one("#screenshot-panel", ScreenshotPanel)
        screenshot_panel.update_screenshots(dict(project.latest_screenshots))

        # Update status bar
        status_bar = self.query_one("#status-bar", StatusBar)
        status_bar.iteration = project.iteration_count
        status_bar.original_request = project.original_request

        # Update request display
        self.query_one("#request-display", Static).update(
            project.original_request or "(No request yet)"
        )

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
