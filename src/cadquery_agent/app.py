"""Main CadQuery Agent TUI application."""

import asyncio
import contextlib
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import Hit, Hits, Provider
from textual.screen import Screen
from textual.widgets import Footer, Header, Static

if TYPE_CHECKING:
    from cadquery_agent.app import CadQueryAgentApp

from cadquery_agent.cadquery.executor import CadQueryExecutor, ExecutionResult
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
from cadquery_agent.tui.widgets import (
    EvaluationRetryDialog,
    InputPrompt,
    ProgressDialog,
    TimeoutDialog,
)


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
- /editor   - Open code in external editor
- /eval     - Evaluate design against requirements
- /cancel   - Cancel running evaluation
- /export   - Export current model (step, stl, py)
- /quit     - Exit the application

## Keyboard Shortcuts (work globally)
- F5           - Re-render current code
- Ctrl+V       - Evaluate design
- Ctrl+R       - Regenerate current design
- Ctrl+E       - Toggle code editing mode
- Ctrl+O       - Open code in external editor
- Ctrl+S       - Save project
- Ctrl+X       - Export model
- Ctrl+N       - New project
- Ctrl+B       - Rollback to viewed iteration
- Ctrl+Q       - Quit
- Escape       - Cancel evaluation
- F1           - Show this help
- Alt+◀ / Alt+▶  - Navigate iteration history (always works)
- ◀ / ▶          - Navigate history (when not typing)
- ▲ / ▼        - Browse command history (in prompt)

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


class CadQueryCommands(Provider):
    """Command provider for CadQuery Agent commands."""

    async def search(self, query: str) -> Hits:
        """Search for commands matching the query."""
        # Keyboard shortcut commands (name, shortcut, action, description)
        shortcut_commands = [
            ("Re-render", "F5", "rerender", "Re-render current code without calling LLM"),
            ("Regenerate", "Ctrl+R", "regenerate", "Regenerate current design from scratch"),
            ("Edit Code", "Ctrl+E", "toggle_edit", "Toggle code editing mode"),
            ("Open in Editor", "Ctrl+O", "open_in_editor", "Open code in default external editor"),
            ("Save Project", "Ctrl+S", "save", "Save current project"),
            ("Export Model", "Ctrl+X", "export", "Export model to STEP, STL, or Python"),
            ("New Project", "Ctrl+N", "new_project", "Start a new design project"),
            ("Rollback", "Ctrl+B", "rollback", "Rollback to viewed iteration"),
            ("Evaluate Design", "Ctrl+V", "evaluate", "Evaluate design against requirements"),
            ("Previous Iteration", "←", "prev_iteration", "Navigate to previous iteration"),
            ("Next Iteration", "→", "next_iteration", "Navigate to next iteration"),
            ("Help", "F1", "help", "Show help screen"),
            ("Cancel", "Escape", "cancel_eval", "Cancel running task"),
            ("Quit", "Ctrl+Q", "quit", "Exit the application"),
        ]

        # Slash commands (name, command, description)
        slash_commands = [
            ("Help", "/help", "Show help screen with all commands"),
            ("New Project", "/new", "Start a new design project"),
            ("Save Project", "/save", "Save current project to disk"),
            ("Load Project", "/load", "Load a saved project by ID"),
            ("List Projects", "/list", "Browse and load saved projects"),
            ("Re-render", "/render", "Re-render current code"),
            ("Open in Editor", "/editor", "Open code in default external editor"),
            ("Evaluate", "/eval", "Evaluate design against requirements"),
            ("Cancel", "/cancel", "Cancel running evaluation"),
            ("Export", "/export", "Export model (step, stl, py)"),
            ("Quit", "/quit", "Exit the application"),
        ]

        matcher = self.matcher(query)

        # Yield keyboard shortcut commands
        for name, shortcut, action, description in shortcut_commands:
            score = matcher.match(f"{name} {description}")
            if score > 0:
                yield Hit(
                    score,
                    matcher.highlight(name),
                    partial(self._run_action, action),
                    help=f"{description} ({shortcut})",
                )

        # Yield slash commands
        for name, command, description in slash_commands:
            score = matcher.match(f"{name} {command} {description}")
            if score > 0:
                yield Hit(
                    score,
                    matcher.highlight(f"{name} ({command})"),
                    partial(self._run_slash_command, command),
                    help=description,
                )

    def _run_action(self, action: str) -> None:
        """Run a screen action."""
        self.app.screen.run_action(action)

    def _run_slash_command(self, command: str) -> None:
        """Run a slash command."""
        if hasattr(self.app, "_handle_command"):
            self.app._handle_command(command)


class CadQueryAgentApp(App):
    """Main CadQuery Agent TUI application."""

    TITLE = "CadQuery Agent"
    COMMANDS = {CadQueryCommands}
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

    # App-level bindings always show in footer regardless of focus
    BINDINGS = [
        Binding("f1", "help", "Help"),
        Binding("f5", "rerender", "Render"),
        Binding("ctrl+e", "toggle_edit", "Edit"),
        Binding("ctrl+r", "regenerate", "Regen"),
        Binding("ctrl+s", "save", "Save"),
        Binding("ctrl+v", "evaluate", "Eval"),
        Binding("ctrl+x", "export", "Export"),
        Binding("ctrl+b", "rollback", "Rollback"),
        Binding("ctrl+n", "new_project", "New"),
        Binding("ctrl+o", "open_in_editor", "ExtEdit"),
        Binding("ctrl+q", "quit", "Quit"),
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+left", "prev_iteration", "◀", show=False),
        Binding("alt+right", "next_iteration", "▶", show=False),
        Binding("tab", "cycle_focus", "Tab: Switch", show=False),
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

    # App-level actions that delegate to MainScreen
    def action_help(self) -> None:
        """Show help screen."""
        self.push_screen("help")

    def action_rerender(self) -> None:
        """Re-render current code."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_rerender()

    def action_toggle_edit(self) -> None:
        """Toggle code edit mode."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_toggle_edit()

    def action_save(self) -> None:
        """Save current project."""
        self._save_project()

    def action_evaluate(self) -> None:
        """Run design evaluation."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_evaluate()

    def action_new_project(self) -> None:
        """Start a new project."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_new_project()

    def action_cancel(self) -> None:
        """Cancel current operation."""
        self._cancel_task()

    def action_prev_iteration(self) -> None:
        """Navigate to previous iteration."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_prev_iteration()

    def action_next_iteration(self) -> None:
        """Navigate to next iteration."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_next_iteration()

    def action_regenerate(self) -> None:
        """Regenerate current design."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_regenerate()

    def action_export(self) -> None:
        """Export model."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_export()

    def action_rollback(self) -> None:
        """Rollback to viewed iteration."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_rollback()

    def action_open_in_editor(self) -> None:
        """Open code in external editor."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.action_open_in_editor()

    def action_cycle_focus(self) -> None:
        """Cycle focus between input prompt and code editor."""
        main_screen = self._get_main_screen()
        if not main_screen:
            return

        # Get the focusable widgets
        try:
            from cadquery_agent.tui.widgets import CodePanel
            from cadquery_agent.tui.widgets.code_editor import CodeEditor
            from cadquery_agent.tui.widgets.input_prompt import HistoryInput

            input_widget = main_screen.query_one("#prompt-input", HistoryInput)
            code_panel = main_screen.query_one("#code-panel", CodePanel)

            # Check if we're in edit mode (CodeEditor exists)
            try:
                code_editor = code_panel.query_one("#code-editor", CodeEditor)
                # We have both input and editor - cycle between them
                if input_widget.has_focus:
                    code_editor.focus()
                else:
                    input_widget.focus()
            except Exception:
                # Not in edit mode - just focus input
                input_widget.focus()
        except Exception:
            pass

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
        elif cmd == "editor":
            self.run_worker(self._open_in_editor(), exclusive=True)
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

    async def _regenerate(self) -> None:
        """Regenerate the design from scratch using the original request."""
        main_screen = self._get_main_screen()
        if not main_screen:
            return

        if not self.project.original_request:
            self._notify("No design to regenerate", severity="warning")
            return

        main_screen.set_loading(True)
        self._show_progress("Regenerating Design", "Calling LLM...")

        try:
            await self._generate_initial(self.project.original_request)

            if not self._check_cancelled():
                main_screen.update_project(self.project)

        except Exception as e:
            self._notify(f"Regeneration error: {e}", severity="error")
        finally:
            self._hide_progress()
            main_screen.set_loading(False)

    async def _execute_and_render(
        self,
        code: str,
        modification_request: str | None = None,
    ) -> None:
        """Execute code and render screenshots."""
        main_screen = self._get_main_screen()

        if self._check_cancelled():
            return

        # Show the generated code immediately so user can see it even if execution fails
        if main_screen:
            try:
                from cadquery_agent.tui.widgets import CodePanel

                code_panel = main_screen.query_one("#code-panel", CodePanel)
                code_panel.set_code(code)
            except Exception:
                pass

        # Execute with interruptible timeout
        self._update_progress("Executing CadQuery code...")
        result = await self._execute_with_timeout(code)

        if result is None:
            # User cancelled - code is already shown, just return
            self._notify("Execution cancelled")
            return

        if not result.success:
            # Show the error alongside the code
            if main_screen:
                main_screen.set_error(result.error)
            # Try to get LLM to fix the error
            await self._handle_execution_error(code, result.error or "Unknown error")
            return

        if self._check_cancelled():
            return

        # Clear any previous error
        if main_screen:
            main_screen.set_error(None)

        self._notify(f"Code executed in {result.execution_time_ms}ms")

        # Render screenshots in thread pool to avoid blocking
        self._update_progress("Rendering views...")
        loop = asyncio.get_event_loop()
        with ThreadPoolExecutor() as pool:
            screenshot_bytes = await loop.run_in_executor(
                pool, self._renderer.render_views, result.result
            )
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
            # Execute with interruptible timeout
            result = await self._execute_with_timeout(code)

            if result is None or self._check_cancelled():
                self._notify("Re-render cancelled")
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

            # Render screenshots in thread pool
            loop = asyncio.get_event_loop()
            with ThreadPoolExecutor() as pool:
                screenshot_bytes = await loop.run_in_executor(
                    pool, self._renderer.render_views, result.result
                )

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

    async def _open_in_editor(self) -> None:
        """Open current code in the default external editor and re-render when done."""
        main_screen = self._get_main_screen()
        code = self.project.current_code

        if not code:
            self._notify("No code to edit", severity="warning")
            return

        # Create a temp file with the code
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            prefix="cadquery_",
            delete=False,
        ) as f:
            f.write(code)
            temp_path = Path(f.name)

        try:
            # Get the editor command
            editor = self._get_editor_command()
            if not editor:
                self._notify(
                    "No editor found. Set $EDITOR or $VISUAL environment variable.",
                    severity="error",
                )
                return

            self._notify(f"Opening in {editor}... Save and close to re-render.")

            # Suspend the TUI and run the editor
            with self.suspend():
                # Run the editor and wait for it to complete
                try:
                    subprocess.run([editor, str(temp_path)], check=True)
                except subprocess.CalledProcessError as e:
                    self._notify(f"Editor exited with error: {e}", severity="error")
                    return
                except FileNotFoundError:
                    self._notify(f"Editor not found: {editor}", severity="error")
                    return

            # Read the edited code
            edited_code = temp_path.read_text()

            # Check if code changed
            if edited_code == code:
                self._notify("No changes made")
                return

            # Update the code panel immediately
            if main_screen:
                try:
                    from cadquery_agent.tui.widgets import CodePanel

                    code_panel = main_screen.query_one("#code-panel", CodePanel)
                    code_panel.set_code(edited_code)
                except Exception:
                    pass

            # Execute and render the new code
            self._show_progress("Re-rendering", "Executing edited code...")

            if main_screen:
                main_screen.set_loading(True)

            try:
                result = await self._execute_with_timeout(edited_code)

                if result is None or self._check_cancelled():
                    self._notify("Re-render cancelled")
                    return

                if not result.success:
                    if main_screen:
                        main_screen.set_error(result.error)
                    self._notify(f"Execution error: {result.error}", severity="error")
                    # Still save the code as a new iteration with error
                    self.project.add_iteration(
                        code=edited_code,
                        modification_request="[Edited in external editor]",
                        error=result.error,
                    )
                    self._storage.save(self.project)
                    if main_screen:
                        main_screen.update_project(self.project)
                    return

                # Clear any previous error
                if main_screen:
                    main_screen.set_error(None)

                self._update_progress("Rendering views...")

                # Render screenshots in thread pool
                loop = asyncio.get_event_loop()
                with ThreadPoolExecutor() as pool:
                    screenshot_bytes = await loop.run_in_executor(
                        pool, self._renderer.render_views, result.result
                    )

                if self._check_cancelled():
                    return

                # Save screenshots
                iteration_num = self.project.iteration_count + 1
                screenshot_paths = self._storage.save_screenshots(
                    self.project.id,
                    iteration_num,
                    screenshot_bytes,
                )

                # Add new iteration
                self.project.add_iteration(
                    code=edited_code,
                    modification_request="[Edited in external editor]",
                    screenshots=screenshot_paths,
                )

                self._storage.save(self.project)

                if main_screen:
                    main_screen.update_project(self.project)

                self._notify("Code updated and re-rendered successfully")

            finally:
                self._hide_progress()
                if main_screen:
                    main_screen.set_loading(False)

        finally:
            # Clean up temp file
            with contextlib.suppress(Exception):
                temp_path.unlink()

    def _get_editor_command(self) -> str | None:
        """Get the editor command from environment or common defaults."""
        # Check environment variables first
        for var in ("VISUAL", "EDITOR"):
            editor = os.environ.get(var)
            if editor:
                return editor

        # Try common editors
        common_editors = ["code", "vim", "nvim", "nano", "vi", "emacs", "gedit", "kate"]
        for editor in common_editors:
            if shutil.which(editor):
                return editor

        return None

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

        def save_failed_iteration() -> None:
            """Save the current failed code to project history."""
            self.project.add_iteration(
                code=current_code,
                error=current_error,
            )
            self._storage.save(self.project)
            if main_screen:
                main_screen.update_project(self.project)

        for attempt in range(max_retries):
            if self._check_cancelled():
                self._notify("Fix cancelled - saving failed code")
                save_failed_iteration()
                return

            # Show the error immediately in the UI
            if main_screen:
                main_screen.set_error(current_error)

            self._update_progress(f"Fixing error (attempt {attempt + 1}/{max_retries})...")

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
                self._notify("Fix cancelled - saving failed code")
                save_failed_iteration()
                return

            fixed_code = extract_code_from_response(response.content)

            self._update_progress(f"Trying fixed code (attempt {attempt + 1})...")

            # Try executing fixed code with interruptible timeout
            result = await self._execute_with_timeout(fixed_code)

            if result is None:
                self._notify("Fix cancelled - saving failed code")
                save_failed_iteration()
                return

            if result.success:
                if self._check_cancelled():
                    return

                # Success! Render and save in thread pool
                self._update_progress("Rendering fixed code...")
                loop = asyncio.get_event_loop()
                with ThreadPoolExecutor() as pool:
                    screenshot_bytes = await loop.run_in_executor(
                        pool, self._renderer.render_views, result.result
                    )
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

        # Check if current iteration has an error - auto-fail
        current_error = self.project.current_error
        if current_error:
            result = {
                "passed": False,
                "summary": "Code has execution errors and cannot be evaluated",
                "requirements": [],
                "issues": [f"Execution error: {current_error}"],
                "raw": f"FAIL - Execution error: {current_error}",
            }
            self._notify(f"✗ Evaluation FAILED: {result['summary']}", severity="warning")
            if main_screen:
                main_screen.set_evaluation_result(result)

            # Auto-fix if enabled
            if auto_fix is None:
                auto_fix = self.settings.evaluation.auto_fix_on_fail
            if auto_fix:
                # Use error fix flow instead of evaluation fix
                await self._handle_execution_error(
                    self.project.current_code,
                    current_error,
                )
            return result

        # Check if we have screenshots for the current iteration
        viewed_iter = self.project.viewed_iteration
        if not viewed_iter or not viewed_iter.screenshots:
            self._notify("No screenshots to evaluate - render first", severity="warning")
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
                it.modification_request for it in self.project.iterations if it.modification_request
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

            # Debug: log what we're sending
            import logging

            logger = logging.getLogger(__name__)
            logger.info("=== EVALUATION DEBUG ===")
            logger.info(f"Requirements summary:\n{requirements_summary}")
            logger.info(f"Number of screenshots: {len(screenshot_bytes)}")
            logger.info(f"Screenshot sizes: {[(k, len(v)) for k, v in screenshot_bytes.items()]}")
            logger.info(f"Full prompt:\n{prompt}")
            logger.info("=== END DEBUG ===")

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

            # Debug: log raw response
            logger.info(f"=== RAW EVAL RESPONSE ===\n{response.content}\n=== END ===")

            # Parse response
            result = parse_evaluation_response(response.content)
            self._last_evaluation_result = result

            logger.info(f"Parsed result: passed={result['passed']}, summary={result['summary']}")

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
        current_issues = issues
        total_attempts = 0

        while True:
            issues_text = "\n".join(f"- {issue}" for issue in current_issues)

            for _attempt in range(max_attempts):
                total_attempts += 1

                if self._check_cancelled() or self._evaluation_cancelled:
                    self._notify("Evaluation fix cancelled")
                    return

                self._update_progress(f"Fixing issues (attempt {total_attempts})...")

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

                self._update_progress(f"Executing fixed code (attempt {total_attempts})...")

                # Execute fixed code with interruptible timeout
                result = await self._execute_with_timeout(fixed_code)

                if result is None:
                    self._notify("Evaluation fix cancelled")
                    return

                if not result.success:
                    self._notify(
                        f"Fix attempt {total_attempts} failed to execute: {result.error}",
                        severity="warning",
                    )
                    current_code = fixed_code
                    continue

                if self._check_cancelled():
                    return

                # Render and save in thread pool
                self._update_progress("Rendering fixed design...")
                loop = asyncio.get_event_loop()
                with ThreadPoolExecutor() as pool:
                    screenshot_bytes = await loop.run_in_executor(
                        pool, self._renderer.render_views, result.result
                    )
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
                        f"✓ Fixed and passed after {total_attempts} attempt(s)!",
                    )
                    return

                # Update for next attempt
                current_code = fixed_code
                if re_eval_result and re_eval_result["issues"]:
                    current_issues = re_eval_result["issues"]
                    issues_text = "\n".join(f"- {issue}" for issue in current_issues)

            # Max attempts reached - ask user if they want to continue
            self._hide_progress()

            user_choice = await self.push_screen_wait(
                EvaluationRetryDialog(
                    attempts=total_attempts,
                    issues=current_issues,
                )
            )

            if user_choice == "give_up":
                self._notify(
                    f"Gave up after {total_attempts} attempts",
                    severity="warning",
                )
                return

            # User wants to continue - show progress again
            self._show_progress("Fixing Issues", f"Continuing (attempt {total_attempts + 1})...")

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
            with contextlib.suppress(Exception):
                self._progress_dialog.complete()
            self._progress_dialog = None

    def _check_cancelled(self) -> bool:
        """Check if the current task was cancelled."""
        if self._progress_dialog and self._progress_dialog.cancelled:
            self._task_cancelled = True
        return self._task_cancelled

    async def _execute_with_timeout(
        self,
        code: str,
    ) -> ExecutionResult | None:
        """
        Execute CadQuery code with interruptible timeout.

        If execution times out, asks the user if they want to continue waiting.
        Returns None if the user cancels.
        """

        loop = asyncio.get_event_loop()

        # Execute with initial timeout
        with ThreadPoolExecutor() as pool:
            result = await loop.run_in_executor(pool, self._executor.execute, code)

        # Check if timed out and process is still running
        while result.is_timed_out:
            if self._check_cancelled():
                CadQueryExecutor.kill_execution(result)
                return None

            # Hide progress dialog before showing timeout dialog
            was_showing_progress = self._progress_dialog is not None
            if was_showing_progress:
                self._hide_progress()

            # Ask user if they want to continue
            user_choice = await self.push_screen_wait(
                TimeoutDialog(elapsed_seconds=result.execution_time_ms / 1000)
            )

            if user_choice == "cancel":
                CadQueryExecutor.kill_execution(result)
                return None

            # User wants to continue - show progress again and wait more
            if was_showing_progress:
                self._show_progress("Executing", "Continuing execution...")
            else:
                self._update_progress("Continuing execution...")

            # Continue waiting for another 30 seconds
            with ThreadPoolExecutor() as pool:
                result = await loop.run_in_executor(
                    pool,
                    self._executor.continue_waiting,
                    result,
                    30.0,
                )

        return result

    def _get_current_screenshot_bytes(self) -> dict[ViewType, bytes]:
        """Get current screenshots as bytes."""
        screenshots: dict[ViewType, bytes] = {}
        for view_type, path in self.project.latest_screenshots.items():
            if path.exists():
                screenshots[view_type] = path.read_bytes()
        return screenshots

    def _save_project(self) -> None:
        """Save the current project."""
        self._storage.save(self.project)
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
            # Handle Assembly by converting to compound
            export_obj = result.result
            if hasattr(export_obj, "toCompound"):
                # Assembly - convert to compound for export
                export_obj = export_obj.toCompound()

            if format_str == "step":
                cq.exporters.export(export_obj, str(export_path), exportType="STEP")
            elif format_str == "stl":
                cq.exporters.export(export_obj, str(export_path), exportType="STL")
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
