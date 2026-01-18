"""Main TUI screen for the CadQuery Agent."""

from textual.app import ComposeResult
from textual.binding import Binding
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

    # Use priority=True for shortcuts that must work globally (even when input is focused)
    BINDINGS = [
        Binding("f5", "rerender", "Re-render", priority=True),
        Binding("ctrl+r", "regenerate", "Regenerate", priority=True),
        Binding("ctrl+e", "toggle_edit", "Edit Code", priority=True),
        Binding("ctrl+o", "open_in_editor", "Open Editor", priority=True),
        Binding("ctrl+s", "save", "Save", priority=True),
        Binding("ctrl+x", "export", "Export", priority=True),
        Binding("ctrl+n", "new_project", "New", priority=True),
        Binding("ctrl+q", "quit", "Quit", priority=True),
        Binding("ctrl+b", "rollback", "Rollback", priority=True),
        Binding("ctrl+v", "evaluate", "Evaluate", priority=True),
        Binding("escape", "cancel_eval", "Cancel", priority=True),
        Binding("f1", "help", "Help", priority=True),
        # Iteration navigation - Alt+arrows always work, plain arrows only when not in input
        Binding("alt+left", "prev_iteration", "Prev", priority=True, show=False),
        Binding("alt+right", "next_iteration", "Next", priority=True, show=False),
        Binding("left", "prev_iteration", "◀ Prev", priority=False),
        Binding("right", "next_iteration", "Next ▶", priority=False),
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
            viewed_iteration=self.project.viewed_index + 1,
            total_iterations=self.project.iteration_count,
            original_request=self.project.original_request,
            is_viewing_history=not self.project.is_viewing_latest,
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

        # Update code panel and error display
        try:
            code_panel = self.query_one("#code-panel", CodePanel)
            code_panel.set_code(project.current_code)
            code_panel.set_error(project.current_error)
        except Exception as e:
            self.app.notify(f"Code panel error: {e}", severity="error")

        # Update screenshots
        try:
            screenshot_panel = self.query_one("#screenshot-panel", ScreenshotPanel)
            screenshot_panel.update_screenshots(dict(project.latest_screenshots))
        except Exception as e:
            self.app.notify(f"Screenshot panel error: {e}", severity="error")

        # Update status bar
        self._update_status_bar()

        # Force refresh the screen
        self.refresh()

    def _update_status_bar(self) -> None:
        """Update status bar with current project state."""
        try:
            status_bar = self.query_one("#status-bar", StatusBar)
            status_bar.viewed_iteration = self.project.viewed_index + 1
            status_bar.total_iterations = self.project.iteration_count
            status_bar.original_request = self.project.original_request
            status_bar.is_viewing_history = not self.project.is_viewing_latest
        except Exception:
            pass

    def set_error(self, error: str | None) -> None:
        """Set or clear the error display."""
        try:
            code_panel = self.query_one("#code-panel", CodePanel)
            code_panel.set_error(error)
        except Exception:
            pass

    def set_status(self, status: str) -> None:
        """Update the status bar message."""
        self.query_one("#status-bar", StatusBar).status = status

    def set_loading(self, loading: bool) -> None:
        """Enable/disable loading state."""
        input_prompt = self.query_one("#input-prompt", InputPrompt)
        input_prompt.disabled = loading
        if loading:
            self.set_status("Processing...")
        else:
            self.set_status("Ready")
            # Refocus the input after loading completes
            input_prompt.focus_input()

    def action_toggle_edit(self) -> None:
        """Toggle code edit mode."""
        self._edit_mode = not self._edit_mode
        code_panel = self.query_one("#code-panel", CodePanel)
        code_panel.editable = self._edit_mode
        if self._edit_mode:
            self.app.notify("Edit mode enabled - modify the code and press Ctrl+E to exit")
        else:
            # Get edited code and update project
            edited_code = code_panel.get_code()
            if edited_code != self.project.current_code:
                self.app.notify("Code modified - use /render to re-render")
            else:
                self.app.notify("Edit mode disabled")

    def action_help(self) -> None:
        """Show help screen."""
        self.app.push_screen("help")

    def action_new_project(self) -> None:
        """Start a new project."""
        self.project = Project()
        self.update_project(self.project)
        self.set_status("New project")

    def action_rerender(self) -> None:
        """Re-render the current code without calling LLM."""
        if not self.project.current_code:
            self.app.notify("No code to render", severity="warning")
            return
        self.app.run_worker(self.app._rerender_current(), exclusive=True)

    def action_open_in_editor(self) -> None:
        """Open code in external editor."""
        if not self.project.current_code:
            self.app.notify("No code to edit", severity="warning")
            return
        self.app.run_worker(self.app._open_in_editor(), exclusive=True)

    def action_regenerate(self) -> None:
        """Regenerate current design from scratch."""
        if not self.project.original_request:
            self.app.notify("No design to regenerate", severity="warning")
            return
        self.app.run_worker(self.app._regenerate(), exclusive=True)

    def action_save(self) -> None:
        """Save current project."""
        self.app._save_project()

    def action_export(self) -> None:
        """Export model to STEP format."""
        self.app._export_model("step")

    def action_prev_iteration(self) -> None:
        """Navigate to previous iteration."""
        if self.project.view_previous():
            self._refresh_viewed_iteration()

    def action_next_iteration(self) -> None:
        """Navigate to next iteration."""
        if self.project.view_next():
            self._refresh_viewed_iteration()

    def action_rollback(self) -> None:
        """Rollback to the currently viewed iteration."""
        if not self.project.is_viewing_latest and self.project.iteration_count > 0:
            viewed_num = self.project.viewed_index + 1
            self.project.rollback_to_viewed()
            self._refresh_viewed_iteration()
            self.app.notify(f"Rolled back to iteration {viewed_num}")
        elif self.project.is_viewing_latest:
            self.app.notify("Already at latest iteration", severity="warning")

    def _refresh_viewed_iteration(self) -> None:
        """Refresh the display for the currently viewed iteration."""
        # Update code panel
        try:
            code_panel = self.query_one("#code-panel", CodePanel)
            code_panel.set_code(self.project.current_code)
            code_panel.set_error(self.project.current_error)
        except Exception:
            pass

        # Update screenshots
        try:
            screenshot_panel = self.query_one("#screenshot-panel", ScreenshotPanel)
            screenshot_panel.update_screenshots(dict(self.project.latest_screenshots))
        except Exception:
            pass

        # Update status bar
        self._update_status_bar()
        self.refresh()

    def action_evaluate(self) -> None:
        """Trigger design evaluation against requirements."""
        if not self.project.current_code:
            self.app.notify("No code to evaluate", severity="warning")
            return
        self.app.run_worker(self.app._run_evaluation(show_dialog=True), exclusive=True)

    def action_cancel_eval(self) -> None:
        """Cancel any running task."""
        self.app._cancel_task()

    def set_evaluation_result(self, result: dict) -> None:
        """Display the evaluation result in the UI."""
        passed = result.get("passed", False)
        summary = result.get("summary", "")
        requirements = result.get("requirements", [])
        issues = result.get("issues", [])

        # Build result message
        lines = []
        if passed:
            lines.append("[bold green]✓ EVALUATION PASSED[/bold green]")
        else:
            lines.append("[bold red]✗ EVALUATION FAILED[/bold red]")

        if summary:
            lines.append(f"[dim]{summary}[/dim]")

        # Show requirements status
        if requirements:
            lines.append("")
            lines.append("[bold]Requirements:[/bold]")
            for req in requirements:
                met = req.get("met", False)
                desc = req.get("description", "")
                if met:
                    lines.append(f"  [green]✓[/green] {desc}")
                else:
                    lines.append(f"  [red]✗[/red] {desc}")

        # Show issues if failed
        if not passed and issues:
            lines.append("")
            lines.append("[bold]Issues to fix:[/bold]")
            for issue in issues:
                lines.append(f"  [yellow]•[/yellow] {issue}")

        # Update status bar with summary
        status_msg = "✓ Passed" if passed else f"✗ Failed: {len(issues)} issue(s)"
        self.set_status(status_msg)

        # Show detailed result in code panel's error area (repurposed for evaluation)
        try:
            code_panel = self.query_one("#code-panel", CodePanel)
            if not passed:
                # Show issues as an "evaluation" message (not exactly an error)
                eval_text = "\n".join(lines)
                code_panel.set_error(eval_text)
            else:
                # Clear any error display on pass
                code_panel.set_error(None)
        except Exception:
            pass
