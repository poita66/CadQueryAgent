"""Screenshot grid widget for displaying multi-view renders."""

from pathlib import Path

from rich.console import RenderableType
from rich.panel import Panel
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Grid
from textual.reactive import reactive
from textual.widgets import Static

from cadquery_agent.models import ViewType


class ScreenshotView(Static):
    """Single screenshot view with label."""

    DEFAULT_CSS = """
    ScreenshotView {
        height: 100%;
        width: 100%;
        border: solid $surface-lighten-1;
        content-align: center middle;
    }

    ScreenshotView > .view-label {
        text-style: bold;
        color: $text-muted;
    }
    """

    image_path: reactive[Path | None] = reactive(None)
    view_type: reactive[ViewType | None] = reactive(None)

    def __init__(
        self,
        view_type: ViewType | None = None,
        image_path: Path | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.view_type = view_type
        self.image_path = image_path

    def render(self) -> RenderableType:
        """Render the screenshot view."""
        label = self.view_type.value.title() if self.view_type else "View"

        if self.image_path and self.image_path.exists():
            # Show path info (actual image display depends on terminal support)
            content = Text.assemble(
                (f"{label}\n", "bold"),
                (f"[{self.image_path.name}]", "dim"),
            )
        else:
            content = Text.assemble(
                (f"{label}\n", "bold"),
                ("No render", "dim italic"),
            )

        return Panel(content, border_style="dim")


class ScreenshotGrid(Grid):
    """2x2 grid of screenshot views."""

    DEFAULT_CSS = """
    ScreenshotGrid {
        grid-size: 2 2;
        grid-gutter: 1;
        height: 100%;
        padding: 1;
    }
    """

    screenshots: reactive[dict[ViewType, Path]] = reactive({}, init=False)

    def __init__(
        self,
        screenshots: dict[ViewType, Path] | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._screenshots = screenshots or {}

    def compose(self) -> ComposeResult:
        """Compose the screenshot grid."""
        view_order = [ViewType.FRONT, ViewType.RIGHT, ViewType.TOP, ViewType.ISOMETRIC]
        for view_type in view_order:
            yield ScreenshotView(
                view_type=view_type,
                image_path=self._screenshots.get(view_type),
                id=f"view-{view_type.value}",
            )

    def update_screenshots(self, screenshots: dict[ViewType, Path]) -> None:
        """Update all screenshot views."""
        self._screenshots = screenshots
        for view_type in ViewType:
            try:
                view = self.query_one(f"#view-{view_type.value}", ScreenshotView)
                view.image_path = screenshots.get(view_type)
            except Exception:
                pass  # View might not exist yet


class ScreenshotPanel(Static):
    """Panel containing screenshot grid with header."""

    DEFAULT_CSS = """
    ScreenshotPanel {
        height: 100%;
        border: solid $primary;
    }

    ScreenshotPanel > .screenshot-header {
        background: $primary;
        color: $text;
        text-style: bold;
        padding: 0 1;
        height: 1;
    }
    """

    def __init__(
        self,
        screenshots: dict[ViewType, Path] | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._screenshots = screenshots or {}

    def compose(self) -> ComposeResult:
        """Compose the screenshot panel."""
        yield Static("Model Views", classes="screenshot-header")
        yield ScreenshotGrid(self._screenshots, id="screenshot-grid")

    def update_screenshots(self, screenshots: dict[ViewType, Path]) -> None:
        """Update screenshots in the grid."""
        self._screenshots = screenshots
        try:
            grid = self.query_one("#screenshot-grid", ScreenshotGrid)
            grid.update_screenshots(screenshots)
        except Exception:
            pass
