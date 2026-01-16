"""Screenshot grid widget for displaying multi-view renders."""

from pathlib import Path

from rich.console import RenderableType, Group
from rich.panel import Panel
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Grid, VerticalScroll
from textual.widgets import Static

from cadquery_agent.models import ViewType
from cadquery_agent.tui.kitty_image import KittyImage, is_kitty_terminal


class ScreenshotView(Static):
    """Single screenshot view with label."""

    DEFAULT_CSS = """
    ScreenshotView {
        content-align: center middle;
        height: auto;
        min-height: 5;
    }
    """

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
        self._view_type = view_type
        self._image_path = image_path

    def set_image_path(self, path: Path | None) -> None:
        """Update the image path and refresh."""
        self._image_path = path
        self.refresh()

    def render(self) -> RenderableType:
        """Render the screenshot view."""
        label = self._view_type.value.title() if self._view_type else "View"
        label_text = Text(f"{label}", style="bold")

        if self._image_path and self._image_path.exists():
            if is_kitty_terminal():
                # Use Kitty graphics protocol for inline images
                image = KittyImage(
                    image_path=self._image_path,
                    columns=30,
                    rows=8,
                    placeholder=f"[{self._image_path.name}]",
                )
                content = Group(label_text, image)
            else:
                # Fallback: show file path
                content = Text.assemble(
                    (f"{label}\n", "bold"),
                    (f"[{self._image_path.name}]", "dim"),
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
        grid-rows: 1fr 1fr;
        padding: 1;
        height: 100%;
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
                view.set_image_path(screenshots.get(view_type))
            except Exception:
                pass  # View might not exist yet
        self.refresh()


class ScreenshotPanel(VerticalScroll):
    """Panel containing screenshot grid with header."""

    DEFAULT_CSS = """
    ScreenshotPanel {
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
            self.refresh()
        except Exception:
            pass
