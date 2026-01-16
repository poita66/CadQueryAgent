"""Main CadQuery Agent TUI application."""

from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, Static

from cadquery_agent.cadquery.executor import CadQueryExecutor
from cadquery_agent.config import Settings, get_settings
from cadquery_agent.llm.client import LLMClient, LLMMessage, create_llm_client
from cadquery_agent.llm.prompts import (
    EVALUATION_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    build_error_fix_prompt,
    build_evaluation_fix_prompt,
    build_evaluation_prompt,
    build_initial_prompt,
    build_iteration_prompt,
    build_requirements_summary,
    extract_code_from_response,
    parse_evaluation_response,
)
from cadquery_agent.models import Project, ViewType
from cadquery_agent.renderer.pyvista import PyVistaRenderer
from cadquery_agent.storage.project import ProjectStorage
from cadquery_agent.tui.screens.main import MainScreen
from cadquery_agent.tui.widgets import InputPrompt, ProgressDialog


class HelpScreen(Screen):
    """Help screen showing available commands."""

    BINDINGS = [
        ("escape", "dismiss", "Back"),
        ("q", "dismiss", "Back"),
    ]

    def action_dismiss(self) -> None:
        """Dismiss the help screen."""
        self.app.pop_screen()

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(
            """
# CadQuery Agent - Help

## Commands
- /help     - Show this help
- /new      - Start a new project
- /save     - Save current project
- /load ID  - Load a project by ID
- /list     - Browse and load saved projects
- /render   - Re-render current code
- /eval     - Evaluate design against requirements
- /cancel   - Cancel running evaluation
- /export   - Export current model (step, stl, py)
- /quit     - Exit the application

## Keyboard Shortcuts
- F5        - Re-render current code
- Ctrl+V    - Evaluate design
- Ctrl+R    - Regenerate current design
- Ctrl+E    - Toggle code editing mode
- Ctrl+S    - Save project
- Ctrl+X    - Export model
- Ctrl+N    - New project
- Ctrl+B    - Rollback to viewed iteration
- Ctrl+Q    - Quit
- Escape    - Cancel evaluation
- F1        - Show this help
- ◀ / ▶     - Navigate iteration history
- ▲ / ▼     - Browse command history (in prompt)

## Evaluation
After generating code, the design is automatically evaluated
against your requirements. If issues are found, the agent
will attempt to fix them automatically.

Disable auto-eval: Set CADQUERY_AGENT_EVALUATION__AUTO_EVALUATE=false
Disable auto-fix:  Set CADQUERY_AGENT_EVALUATION__AUTO_FIX_ON_FAIL=false

Press ESC or Q to return.
            """,
            id="help-content",
        )
        yield Footer()


class CadQueryAgentApp(App):
    """Main CadQuery Agent TUI application."""

    TITLE = "CadQuery Agent"
    CSS = """
    Screen {
        background: $surface;
    }

    #help-content {
        padding: 2;
        margin: 1;
        background: $surface;
    }
    """

    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit", show=True),
    ]

    SCREENS = {
        "main": MainScreen,
        "help": HelpScreen,
    }

    def __init__(
        self,
        settings: Settings | None = None,
        project: Project | None = None,
    ) -> None:
        super().__init__()
        self.settings = settings or get_settings()
        self.project = project or Project()

        # Initialize components
        self._llm_client: LLMClient | None = None
        self._executor = CadQueryExecutor(
            timeout_seconds=self.settings.executor.timeout_seconds,
            memory_limit_mb=self.settings.executor.memory_limit_mb,
        )
        self._renderer = PyVistaRenderer(
            resolution=self.settings.renderer.resolution,
            background_color=self.settings.renderer.background_color,
            model_color=self.settings.renderer.model_color,
            edge_color=self.settings.renderer.edge_color,
            show_edges=self.settings.renderer.show_edges,
        )
        self._storage = ProjectStorage(self.settings.storage.projects_dir)

        # Task/evaluation state
        self._task_cancelled = False
        self._evaluation_cancelled = False
        self._last_evaluation_result: dict | None = None
        self._progress_dialog: ProgressDialog | None = None

    def get_llm_client(self) -> LLMClient:
        """Get or create the LLM client."""
        if self._llm_client is None:
            self._llm_client = create_llm_client(
                provider=self.settings.llm.provider,
                model=self.settings.llm.model,
                base_url=self.settings.llm.base_url,
            )
        return self._llm_client

    def on_mount(self) -> None:
        """Set up the application on mount."""
        self.push_screen(MainScreen(project=self.project))

    def on_input_prompt_submitted(self, event: InputPrompt.Submitted) -> None:
        """Handle user input submission."""
        value = event.value.strip()

        # Handle commands
        if value.startswith("/"):
            self._handle_command(value)
        else:
            # Treat as modification request - use Textual's worker
            self.run_worker(self._handle_modification(value), exclusive=True)

    def _handle_command(self, command: str) -> None:
        """Handle slash commands."""
        parts = command[1:].split(maxsplit=1)
        cmd = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""

        if cmd == "help":
            self.push_screen("help")
        elif cmd == "new":
            self.project = Project()
            self._update_main_screen()
            self._notify("New project started")
        elif cmd == "save":
            self._save_project()
        elif cmd == "load":
            self._load_project(args)
        elif cmd == "list":
            self._list_projects()
        elif cmd == "render":
            self.run_worker(self._rerender_current(), exclusive=True)
        elif cmd == "eval":
            self.run_worker(self._run_evaluation(show_dialog=True), exclusive=True)
        elif cmd == "cancel":
            self._cancel_evaluation()
        elif cmd == "export":
            self._export_model(args)
        elif cmd == "quit":
            self.exit()
        else:
            self._notify(f"Unknown command: {cmd}", severity="warning")

    async def _handle_modification(self, request: str) -> None:
        """Handle a modification or initial design request."""
        main_screen = self._get_main_screen()
        if not main_screen:
            return

        main_screen.set_loading(True)

        # Show progress dialog
        if not self.project.original_request:
            self._show_progress("Generating Design", "Calling LLM...")
        else:
            self._show_progress("Modifying Design", "Preparing request...")

        try:
            if not self.project.original_request:
                # Initial request
                self.project.original_request = request
                await self._generate_initial(request)
            else:
                # Iteration request
                await self._generate_iteration(request)

            if not self._check_cancelled():
                main_screen.update_project(self.project)

        except Exception as e:
            self._notify(f"Error: {e}", severity="error")
        finally:
            self._hide_progress()
            main_screen.set_loading(False)

    async def _generate_initial(self, request: str) -> None:
        """Generate initial CadQuery code from request."""
        self._update_progress("Calling LLM...")

        if self._check_cancelled():
            return

        client = self.get_llm_client()

        # Build prompt
        prompt = build_initial_prompt(request)
        message = LLMMessage(role="user", content=prompt)

        # Call LLM
        response = await client.generate(SYSTEM_PROMPT, [message])

        if self._check_cancelled():
            return

        code = extract_code_from_response(response.content)
        self._notify(f"Received {len(code)} chars of code")

        self._update_progress("Executing code...")

        # Execute and render
        await self._execute_and_render(code)

    async def _generate_iteration(self, modification_request: str) -> None:
        """Generate iteration based on modification request."""
        self._update_progress("Preparing request...")

        if self._check_cancelled():
            return

        client = self.get_llm_client()

        # Get current screenshots as bytes
        screenshot_bytes = self._get_current_screenshot_bytes()

        self._update_progress("Calling LLM with modification...")

        if self._check_cancelled():
            return

        # Build prompt with images
        prompt = build_iteration_prompt(
            original_request=self.project.original_request,
            current_code=self.project.current_code,
            modification_request=modification_request,
        )
        message = LLMMessage(
            role="user",
            content=prompt,
            images=list(screenshot_bytes.values()),
        )

        # Call LLM
        response = await client.generate(SYSTEM_PROMPT, [message])

        if self._check_cancelled():
            return

        code = extract_code_from_response(response.content)

        self._update_progress("Executing modified code...")

        # Execute and render
        await self._execute_and_render(code, modification_request)

    async def _execute_and_render(
        self,
        code: str,
        modification_request: str | None = None,
    ) -> None:
        """Execute code and render screenshots."""
        main_screen = self._get_main_screen()

        if self._check_cancelled():
            return

        # Execute
        self._update_progress("Executing CadQuery code...")
        result = self._executor.execute(code)

        if not result.success:
            # Try to get LLM to fix the error
            await self._handle_execution_error(code, result.error or "Unknown error")
            return

        if self._check_cancelled():
            return

        # Clear any previous error
        if main_screen:
            main_screen.set_error(None)

        self._notify(f"Code executed in {result.execution_time_ms}ms")

        # Render screenshots
        self._update_progress("Rendering views...")
        screenshot_bytes = self._renderer.render_views(result.result)
        self._notify(f"Rendered {len(screenshot_bytes)} views")

        if self._check_cancelled():
            return

        # Save screenshots to files
        iteration_num = self.project.iteration_count + 1
        screenshot_paths = self._storage.save_screenshots(
            self.project.id,
            iteration_num,
            screenshot_bytes,
        )

        # Add iteration to project
        self.project.add_iteration(
            code=code,
            modification_request=modification_request,
            screenshots=screenshot_paths,
        )

        # Save project
        self._storage.save(self.project)

        # Auto-evaluate if enabled
        if self.settings.evaluation.auto_evaluate and not self._check_cancelled():
            if main_screen:
                main_screen.update_project(self.project)
            await self._run_evaluation()

    async def _rerender_current(self) -> None:
        """Re-render the current code without calling LLM or creating new iteration."""
        main_screen = self._get_main_screen()
        code = self.project.current_code

        if not code:
            self._notify("No code to render", severity="warning")
            return

        self._show_progress("Re-rendering", "Executing code...")

        if main_screen:
            main_screen.set_loading(True)

        try:
            # Execute
            result = self._executor.execute(code)

            if self._check_cancelled():
                return

            if not result.success:
                if main_screen:
                    main_screen.set_error(result.error)
                self._notify(f"Execution error: {result.error}", severity="error")
                return

            # Clear any previous error
            if main_screen:
                main_screen.set_error(None)

            self._update_progress("Rendering views...")

            # Render screenshots
            screenshot_bytes = self._renderer.render_views(result.result)

            if self._check_cancelled():
                return

            # Save screenshots, overwriting current iteration's screenshots
            iteration_num = self.project.viewed_index + 1
            if iteration_num < 1:
                iteration_num = 1
            screenshot_paths = self._storage.save_screenshots(
                self.project.id,
                iteration_num,
                screenshot_bytes,
            )

            # Update the current iteration's screenshots
            current_iter = self.project.viewed_iteration
            if current_iter:
                current_iter.screenshots = screenshot_paths

            self._storage.save(self.project)

            # Update the display
            if main_screen:
                main_screen.update_project(self.project)

            self._notify("Re-rendered successfully")

        except Exception as e:
            self._notify(f"Re-render failed: {e}", severity="error")
        finally:
            self._hide_progress()
            if main_screen:
                main_screen.set_loading(False)

        # Save project
        self._storage.save(self.project)

    async def _handle_execution_error(
        self,
        failed_code: str,
        error: str,
        max_retries: int = 3,
    ) -> None:
        """Try to fix code that produced an execution error with retries."""
        main_screen = self._get_main_screen()
        client = self.get_llm_client()

        current_code = failed_code
        current_error = error

        for attempt in range(max_retries):
            if self._check_cancelled():
                self._notify("Fix cancelled")
                return

            # Show the error immediately in the UI
            if main_screen:
                main_screen.set_error(current_error)

            self._update_progress(
                f"Fixing error (attempt {attempt + 1}/{max_retries})..."
            )

            self._notify(
                f"Execution error (attempt {attempt + 1}): {current_error}",
                severity="warning",
            )

            # Ask LLM to fix
            prompt = build_error_fix_prompt(
                original_request=self.project.original_request,
                failed_code=current_code,
                error_message=current_error,
            )
            message = LLMMessage(role="user", content=prompt)

            response = await client.generate(SYSTEM_PROMPT, [message])

            if self._check_cancelled():
                self._notify("Fix cancelled")
                return

            fixed_code = extract_code_from_response(response.content)

            self._update_progress(f"Trying fixed code (attempt {attempt + 1})...")

            # Try executing fixed code
            result = self._executor.execute(fixed_code)

            if result.success:
                if self._check_cancelled():
                    return

                # Success! Render and save
                self._update_progress("Rendering fixed code...")
                screenshot_bytes = self._renderer.render_views(result.result)
                iteration_num = self.project.iteration_count + 1
                screenshot_paths = self._storage.save_screenshots(
                    self.project.id,
                    iteration_num,
                    screenshot_bytes,
                )
                self.project.add_iteration(
                    code=fixed_code,
                    screenshots=screenshot_paths,
                )
                self._storage.save(self.project)
                self._notify(
                    f"Code fixed and rendered successfully (after {attempt + 1} attempt(s))"
                )
                # Update the main screen with new code and screenshots
                if main_screen:
                    main_screen.update_project(self.project)
                    main_screen.set_error(None)
                return  # Success, exit retry loop

            # Update for next retry attempt
            current_code = fixed_code
            current_error = result.error or "Unknown error"

        # All retries exhausted, save the last failed attempt
        self.project.add_iteration(
            code=current_code,
            error=current_error,
        )
        self._notify(
            f"Failed to fix after {max_retries} attempts: {current_error}",
            severity="error",
        )
        # Update main screen with the failed code and error
        if main_screen:
            main_screen.update_project(self.project)

    async def _run_evaluation(
        self,
        auto_fix: bool | None = None,
        show_dialog: bool = False,
    ) -> dict | None:
        """
        Evaluate whether the current design meets all requirements.

        Args:
            auto_fix: Whether to auto-fix on failure. If None, uses settings.
            show_dialog: Whether to show progress dialog (False when called during generation).

        Returns:
            Evaluation result dict or None if cancelled/no code.
        """
        main_screen = self._get_main_screen()
        self._evaluation_cancelled = False

        if not self.project.current_code:
            self._notify("No code to evaluate", severity="warning")
            return None

        if not self.project.original_request:
            self._notify("No requirements to evaluate against", severity="warning")
            return None

        # Check if auto_fix should be used
        if auto_fix is None:
            auto_fix = self.settings.evaluation.auto_fix_on_fail

        # Show dialog if requested (manual evaluation trigger)
        if show_dialog:
            self._show_progress("Evaluating Design", "Preparing evaluation...")
        else:
            self._update_progress("Preparing evaluation...", title="Evaluating Design")

        if main_screen:
            main_screen.set_loading(True)

        try:
            # Build requirements summary
            modification_requests = [
                it.modification_request
                for it in self.project.iterations
                if it.modification_request
            ]
            requirements_summary = build_requirements_summary(
                self.project.original_request,
                modification_requests,
            )

            # Get current screenshots
            screenshot_bytes = self._get_current_screenshot_bytes()

            if self._check_cancelled() or self._evaluation_cancelled:
                self._notify("Evaluation cancelled")
                return None

            self._update_progress("Calling LLM for evaluation...")

            # Build evaluation prompt
            prompt = build_evaluation_prompt(
                requirements_summary=requirements_summary,
                current_code=self.project.current_code,
            )

            client = self.get_llm_client()
            message = LLMMessage(
                role="user",
                content=prompt,
                images=list(screenshot_bytes.values()),
            )

            # Call LLM for evaluation
            response = await client.generate(EVALUATION_SYSTEM_PROMPT, [message])

            if self._check_cancelled() or self._evaluation_cancelled:
                self._notify("Evaluation cancelled")
                return None

            # Parse response
            result = parse_evaluation_response(response.content)
            self._last_evaluation_result = result

            # Show result
            if result["passed"]:
                self._notify(f"✓ Evaluation PASSED: {result['summary']}")
                if main_screen:
                    main_screen.set_evaluation_result(result)
            else:
                self._notify(f"✗ Evaluation FAILED: {result['summary']}", severity="warning")
                if main_screen:
                    main_screen.set_evaluation_result(result)

                # Auto-fix if enabled
                if auto_fix and result["issues"] and not self._check_cancelled():
                    await self._fix_evaluation_issues(
                        requirements_summary=requirements_summary,
                        issues=result["issues"],
                    )

            return result

        except Exception as e:
            self._notify(f"Evaluation error: {e}", severity="error")
            return None
        finally:
            if show_dialog:
                self._hide_progress()
            if main_screen:
                main_screen.set_loading(False)

    async def _fix_evaluation_issues(
        self,
        requirements_summary: str,
        issues: list[str],
    ) -> None:
        """Attempt to fix issues identified during evaluation."""
        main_screen = self._get_main_screen()
        client = self.get_llm_client()
        max_attempts = self.settings.evaluation.max_fix_attempts

        current_code = self.project.current_code
        issues_text = "\n".join(f"- {issue}" for issue in issues)

        for attempt in range(max_attempts):
            if self._check_cancelled() or self._evaluation_cancelled:
                self._notify("Evaluation fix cancelled")
                return

            self._update_progress(
                f"Fixing issues (attempt {attempt + 1}/{max_attempts})..."
            )

            # Build fix prompt
            prompt = build_evaluation_fix_prompt(
                requirements_summary=requirements_summary,
                current_code=current_code,
                evaluation_feedback=issues_text,
            )

            # Get current screenshots for context
            screenshot_bytes = self._get_current_screenshot_bytes()
            message = LLMMessage(
                role="user",
                content=prompt,
                images=list(screenshot_bytes.values()),
            )

            # Call LLM to fix
            response = await client.generate(SYSTEM_PROMPT, [message])
            fixed_code = extract_code_from_response(response.content)

            if self._check_cancelled() or self._evaluation_cancelled:
                self._notify("Evaluation fix cancelled")
                return

            self._update_progress(f"Executing fixed code (attempt {attempt + 1})...")

            # Execute fixed code
            result = self._executor.execute(fixed_code)

            if not result.success:
                self._notify(
                    f"Fix attempt {attempt + 1} failed to execute: {result.error}",
                    severity="warning",
                )
                current_code = fixed_code
                continue

            if self._check_cancelled():
                return

            # Render and save
            self._update_progress("Rendering fixed design...")
            screenshot_bytes = self._renderer.render_views(result.result)
            iteration_num = self.project.iteration_count + 1
            screenshot_paths = self._storage.save_screenshots(
                self.project.id,
                iteration_num,
                screenshot_bytes,
            )
            self.project.add_iteration(
                code=fixed_code,
                modification_request="[Auto-fix from evaluation]",
                screenshots=screenshot_paths,
            )
            self._storage.save(self.project)

            if main_screen:
                main_screen.update_project(self.project)

            if self._check_cancelled() or self._evaluation_cancelled:
                self._notify("Evaluation fix cancelled")
                return

            # Re-evaluate
            self._update_progress("Re-evaluating fixed design...")

            re_eval_result = await self._run_evaluation(auto_fix=False)

            if re_eval_result and re_eval_result["passed"]:
                self._notify(
                    f"✓ Fixed and passed after {attempt + 1} attempt(s)!",
                )
                return

            # Update for next attempt
            current_code = fixed_code
            if re_eval_result and re_eval_result["issues"]:
                issues_text = "\n".join(f"- {issue}" for issue in re_eval_result["issues"])

        self._notify(
            f"Could not fix all issues after {max_attempts} attempts",
            severity="warning",
        )

    def _cancel_evaluation(self) -> None:
        """Cancel any running evaluation."""
        self._evaluation_cancelled = True
        self._task_cancelled = True
        self._notify("Cancelling evaluation...")
        self._hide_progress()

    def _cancel_task(self) -> None:
        """Cancel any running task."""
        self._task_cancelled = True
        self._evaluation_cancelled = True
        self._notify("Cancelling...")
        self._hide_progress()

    def _show_progress(self, title: str = "Processing", status: str = "Please wait...") -> None:
        """Show the progress dialog."""
        self._task_cancelled = False
        self._progress_dialog = ProgressDialog(title=title, status=status)
        self.push_screen(self._progress_dialog)

    def _update_progress(self, status: str, title: str | None = None) -> None:
        """Update the progress dialog status, creating one if needed."""
        if not self._progress_dialog:
            # Create a dialog if one doesn't exist
            self._show_progress(title or "Processing", status)
        else:
            self._progress_dialog.update_status(status)
            if title:
                self._progress_dialog.update_title(title)

    def _hide_progress(self) -> None:
        """Hide the progress dialog if showing."""
        if self._progress_dialog:
            try:
                self._progress_dialog.complete()
            except Exception:
                # Dialog might already be dismissed
                pass
            self._progress_dialog = None

    def _check_cancelled(self) -> bool:
        """Check if the current task was cancelled."""
        if self._progress_dialog and self._progress_dialog.cancelled:
            self._task_cancelled = True
        return self._task_cancelled

    def _get_current_screenshot_bytes(self) -> dict[ViewType, bytes]:
        """Get current screenshots as bytes."""
        screenshots: dict[ViewType, bytes] = {}
        for view_type, path in self.project.latest_screenshots.items():
            if path.exists():
                screenshots[view_type] = path.read_bytes()
        return screenshots

    def _save_project(self) -> None:
        """Save the current project."""
        path = self._storage.save(self.project)
        self._notify(f"Project saved: {self.project.id}")

    def _load_project(self, project_id: str) -> None:
        """Load a project by ID."""
        if not project_id:
            self._notify("Usage: /load <project-id>", severity="warning")
            return

        try:
            self.project = self._storage.load(project_id)
            self._update_main_screen()
            self._notify(f"Loaded project: {project_id}")
        except FileNotFoundError:
            self._notify(f"Project not found: {project_id}", severity="error")

    def _list_projects(self) -> None:
        """List saved projects in a selection screen."""
        from cadquery_agent.tui.screens.project_list import ProjectListScreen

        projects = self._storage.list_projects()
        if not projects:
            self._notify("No saved projects")
            return

        self.push_screen(ProjectListScreen(projects))

    def _export_model(self, format_str: str) -> None:
        """Export the current model."""
        if not self.project.current_code:
            self._notify("No model to export", severity="warning")
            return

        # Default to STEP
        format_str = format_str.lower() or "step"

        # Execute to get result
        result = self._executor.execute(self.project.current_code)
        if not result.success:
            self._notify("Cannot export: code has errors", severity="error")
            return

        # Export
        import cadquery as cq

        export_path = Path.cwd() / f"export_{self.project.id}.{format_str}"

        try:
            if format_str == "step":
                cq.exporters.export(result.result, str(export_path), exportType="STEP")
            elif format_str == "stl":
                cq.exporters.export(result.result, str(export_path), exportType="STL")
            elif format_str == "py":
                export_path.write_text(self.project.current_code)
            else:
                self._notify(f"Unknown format: {format_str}", severity="warning")
                return

            self._notify(f"Exported to: {export_path}")
        except Exception as e:
            self._notify(f"Export failed: {e}", severity="error")

    def _get_main_screen(self) -> MainScreen | None:
        """Get the main screen if it's active."""
        if isinstance(self.screen, MainScreen):
            return self.screen
        return None

    def _update_main_screen(self) -> None:
        """Update the main screen with current project."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.update_project(self.project)

    def _notify(self, message: str, severity: str = "information") -> None:
        """Show a notification."""
        self.notify(message, severity=severity)  # type: ignore


def run_app(
    settings: Settings | None = None,
    project: Project | None = None,
) -> None:
    """Run the CadQuery Agent TUI application."""
    app = CadQueryAgentApp(settings=settings, project=project)
    app.run()
