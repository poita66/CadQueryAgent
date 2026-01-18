"""Screenshot grid widget for displaying multi-view renders."""

from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Grid, Vertical, VerticalScroll
from textual.widgets import Static
from textual_image.widget import Image

from cadquery_agent.models import ViewType


class ScreenshotView(Vertical):
    """Single screenshot view with label and image."""

    can_focus = False

    DEFAULT_CSS = """
    ScreenshotView {
        height: auto;
        min-height: 8;
        border: solid $primary-darken-2;
        padding: 0;
    }

    ScreenshotView > .view-label {
        height: 1;
        background: $primary-darken-2;
        color: $text;
        text-style: bold;
        text-align: center;
    }

    ScreenshotView > .view-image {
        height: 1fr;
        min-height: 6;
    }

    ScreenshotView > .view-placeholder {
        height: 1fr;
        min-height: 6;
        content-align: center middle;
        color: $text-muted;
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

    def compose(self) -> ComposeResult:
        """Compose the screenshot view."""
        label = self._view_type.value.title() if self._view_type else "View"
        yield Static(label, classes="view-label")

        if self._image_path and self._image_path.exists():
            yield Image(self._image_path, classes="view-image", id="image")
        else:
            yield Static("No render", classes="view-placeholder", id="placeholder")

    def set_image_path(self, path: Path | None) -> None:
        """Update the image path and refresh."""
        self._image_path = path

        # Check if we have an existing image widget
        try:
            image_widget = self.query_one("#image", Image)
            if path and path.exists():
                # Update the existing image
                image_widget.image = path
            else:
                # Remove image, show placeholder
                image_widget.remove()
                self.mount(Static("No render", classes="view-placeholder", id="placeholder"))
            return
        except Exception:
            pass

        # Check if we have a placeholder
        try:
            placeholder = self.query_one("#placeholder", Static)
            if path and path.exists():
                # Remove placeholder, add image
                placeholder.remove()
                self.mount(Image(path, classes="view-image", id="image"))
            # else: keep the placeholder
            return
        except Exception:
            pass

        # Neither exists, add appropriate widget
        if path and path.exists():
            self.mount(Image(path, classes="view-image", id="image"))
        else:
            self.mount(Static("No render", classes="view-placeholder", id="placeholder"))


class ScreenshotGrid(Grid):
    """2x2 grid of screenshot views."""

    can_focus = False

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

    # Don't allow focus on the panel itself - it's just for display
    can_focus = False

    DEFAULT_CSS = """
    ScreenshotPanel {
        border: solid $primary;
    }

    ScreenshotPanel:focus-within {
        border: solid $accent;
    }

    ScreenshotPanel > .screenshot-header {
        background: $primary;
        color: $text;
        text-style: bold;
        padding: 0 1;
        height: 1;
    }

    ScreenshotPanel:focus-within > .screenshot-header {
        background: $accent;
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
