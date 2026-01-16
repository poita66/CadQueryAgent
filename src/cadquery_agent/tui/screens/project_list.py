"""Project list screen for browsing and loading saved projects."""

from datetime import datetime
from typing import Any

from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Header, Static


class ProjectListScreen(Screen):
    """Screen for listing and selecting saved projects."""

    DEFAULT_CSS = """
    ProjectListScreen {
        background: $surface;
    }

    #list-header {
        height: 1;
        background: $primary;
        color: $text;
        text-style: bold;
        padding: 0 1;
    }

    #project-table {
        height: 1fr;
        margin: 1;
    }
    """

    BINDINGS = [
        ("escape", "dismiss", "Back"),
        ("q", "dismiss", "Back"),
        ("enter", "select_project", "Load"),
        ("d", "delete_project", "Delete"),
    ]

    def __init__(
        self,
        projects: list[dict[str, Any]],
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._projects = projects

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(
            "Saved Projects (Enter to load, D to delete, Esc to go back)", id="list-header"
        )
        yield DataTable(id="project-table")
        yield Footer()

    def on_mount(self) -> None:
        """Set up the data table."""
        table = self.query_one("#project-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = True

        # Add columns
        table.add_column("ID", key="id", width=10)
        table.add_column("Request", key="request", width=50)
        table.add_column("Iterations", key="iterations", width=12)
        table.add_column("Updated", key="updated", width=20)

        # Add rows
        for project in self._projects:
            # Format the updated date
            try:
                updated = datetime.fromisoformat(project["updated_at"])
                updated_str = updated.strftime("%Y-%m-%d %H:%M")
            except (ValueError, KeyError):
                updated_str = "Unknown"

            # Truncate request if too long
            request = project.get("original_request", "")[:47]
            if len(project.get("original_request", "")) > 47:
                request += "..."

            table.add_row(
                project["id"],
                request,
                str(project.get("iteration_count", 0)),
                updated_str,
                key=project["id"],
            )

        if self._projects:
            table.focus()

    def action_dismiss(self) -> None:
        """Go back to main screen."""
        self.app.pop_screen()

    def _get_selected_project_id(self) -> str | None:
        """Get the project ID of the selected row."""
        table = self.query_one("#project-table", DataTable)
        if table.cursor_row is None or table.row_count == 0:
            return None
        # Get the row key which we set to the project ID
        row_key, _ = table.coordinate_to_cell_key((table.cursor_row, 0))
        return str(row_key.value) if row_key else None

    def action_select_project(self) -> None:
        """Load the selected project."""
        project_id = self._get_selected_project_id()
        if project_id:
            self.app.pop_screen()
            # Load the project
            self.app._load_project(project_id)

    def action_delete_project(self) -> None:
        """Delete the selected project."""
        project_id = self._get_selected_project_id()
        if project_id:
            table = self.query_one("#project-table", DataTable)
            # Delete from storage
            self.app._storage.delete(project_id)
            # Remove from table
            table.remove_row(project_id)
            self.app.notify(f"Deleted project: {project_id}")

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Handle row selection (double-click or Enter)."""
        self.action_select_project()
