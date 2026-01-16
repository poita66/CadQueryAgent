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
    SYSTEM_PROMPT,
    build_error_fix_prompt,
    build_initial_prompt,
    build_iteration_prompt,
    extract_code_from_response,
)
from cadquery_agent.models import Project, ViewType
from cadquery_agent.renderer.pyvista import PyVistaRenderer
from cadquery_agent.storage.project import ProjectStorage
from cadquery_agent.tui.screens.main import MainScreen
from cadquery_agent.tui.widgets import InputPrompt


class HelpScreen(Screen):
    """Help screen showing available commands."""

    BINDINGS = [("escape", "pop_screen", "Back")]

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
- /list     - List saved projects
- /export   - Export current model
- /quit     - Exit the application

## Keyboard Shortcuts
- Ctrl+R    - Regenerate current design
- Ctrl+E    - Toggle code editing mode
- Ctrl+S    - Save project
- Ctrl+X    - Export model
- Ctrl+N    - New project
- Ctrl+Q    - Quit
- F1        - Show this help

## Workflow
1. Enter a design request to generate initial CadQuery code
2. Review the rendered model from multiple views
3. Enter modifications to iterate on the design
4. Save or export when satisfied

Press ESC to return.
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

        try:
            if not self.project.original_request:
                # Initial request
                self.project.original_request = request
                await self._generate_initial(request)
            else:
                # Iteration request
                await self._generate_iteration(request)

            main_screen.update_project(self.project)

        except Exception as e:
            self._notify(f"Error: {e}", severity="error")
        finally:
            main_screen.set_loading(False)

    async def _generate_initial(self, request: str) -> None:
        """Generate initial CadQuery code from request."""
        main_screen = self._get_main_screen()
        if main_screen:
            main_screen.set_status("Calling LLM...")

        client = self.get_llm_client()

        # Build prompt
        prompt = build_initial_prompt(request)
        message = LLMMessage(role="user", content=prompt)

        # Call LLM
        self._notify("Generating code from LLM...")
        response = await client.generate(SYSTEM_PROMPT, [message])
        code = extract_code_from_response(response.content)
        self._notify(f"Received {len(code)} chars of code")

        if main_screen:
            main_screen.set_status("Executing code...")

        # Execute and render
        await self._execute_and_render(code)

    async def _generate_iteration(self, modification_request: str) -> None:
        """Generate iteration based on modification request."""
        client = self.get_llm_client()

        # Get current screenshots as bytes
        screenshot_bytes = self._get_current_screenshot_bytes()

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
        code = extract_code_from_response(response.content)

        # Execute and render
        await self._execute_and_render(code, modification_request)

    async def _execute_and_render(
        self,
        code: str,
        modification_request: str | None = None,
    ) -> None:
        """Execute code and render screenshots."""
        main_screen = self._get_main_screen()

        # Execute
        if main_screen:
            main_screen.set_status("Executing CadQuery code...")
        result = self._executor.execute(code)

        if not result.success:
            # Try to get LLM to fix the error
            await self._handle_execution_error(code, result.error or "Unknown error")
            return

        self._notify(f"Code executed in {result.execution_time_ms}ms")

        # Render screenshots
        if main_screen:
            main_screen.set_status("Rendering views...")
        screenshot_bytes = self._renderer.render_views(result.result)
        self._notify(f"Rendered {len(screenshot_bytes)} views")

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

    async def _handle_execution_error(self, failed_code: str, error: str) -> None:
        """Try to fix code that produced an execution error."""
        self._notify(f"Execution error: {error}", severity="warning")

        # Ask LLM to fix
        client = self.get_llm_client()
        prompt = build_error_fix_prompt(
            original_request=self.project.original_request,
            failed_code=failed_code,
            error_message=error,
        )
        message = LLMMessage(role="user", content=prompt)

        response = await client.generate(SYSTEM_PROMPT, [message])
        fixed_code = extract_code_from_response(response.content)

        # Try executing fixed code
        result = self._executor.execute(fixed_code)

        if result.success:
            # Success! Render and save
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
            self._notify("Code fixed and rendered successfully")
        else:
            # Still failing, add iteration with error
            self.project.add_iteration(
                code=fixed_code,
                error=result.error,
            )
            self._notify(f"Fix attempt failed: {result.error}", severity="error")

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
        """List saved projects."""
        projects = self._storage.list_projects()
        if not projects:
            self._notify("No saved projects")
            return

        # Show in notification for now
        lines = ["Saved projects:"]
        for p in projects[:10]:
            lines.append(f"  {p['id']}: {p['original_request']}")
        self._notify("\n".join(lines))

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
