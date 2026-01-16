"""PyVista-based renderer for CadQuery models."""

import io
import tempfile
from enum import Enum
from pathlib import Path
from typing import Any

import pyvista as pv


class ViewType(str, Enum):
    """Camera view types for rendering."""

    FRONT = "front"
    RIGHT = "right"
    TOP = "top"
    ISOMETRIC = "isometric"


# Camera positions for each view type (position, focal_point, up_vector)
VIEW_CAMERAS: dict[ViewType, tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = {
    ViewType.FRONT: ((0, -1, 0), (0, 0, 0), (0, 0, 1)),
    ViewType.RIGHT: ((1, 0, 0), (0, 0, 0), (0, 0, 1)),
    ViewType.TOP: ((0, 0, 1), (0, 0, 0), (0, 1, 0)),
    ViewType.ISOMETRIC: ((1, -1, 1), (0, 0, 0), (0, 0, 1)),
}


class PyVistaRenderer:
    """Renders CadQuery models to images using PyVista."""

    def __init__(
        self,
        resolution: tuple[int, int] = (800, 600),
        background_color: str = "white",
        edge_color: str = "black",
        model_color: str = "#4a90d9",
        show_edges: bool = True,
        edge_width: float = 1.0,
    ) -> None:
        self.resolution = resolution
        self.background_color = background_color
        self.edge_color = edge_color
        self.model_color = model_color
        self.show_edges = show_edges
        self.edge_width = edge_width

        # Enable off-screen rendering
        pv.OFF_SCREEN = True

    def _cadquery_to_mesh(self, cq_object: Any) -> pv.PolyData:
        """Convert a CadQuery object to a PyVista mesh."""
        # Export to temporary STEP file and import
        with tempfile.NamedTemporaryFile(suffix=".stl", delete=False) as f:
            temp_path = f.name

        try:
            # CadQuery export
            import cadquery as cq

            # Get the underlying shape
            if hasattr(cq_object, "val"):
                shape = cq_object.val()
            else:
                shape = cq_object

            # Export as STL (mesh format for PyVista)
            cq.exporters.export(cq_object, temp_path, exportType="STL")

            # Read into PyVista
            mesh = pv.read(temp_path)
            return mesh
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def render_view(
        self,
        cq_object: Any,
        view: ViewType,
        output_path: Path | None = None,
    ) -> bytes:
        """
        Render a CadQuery object from a specific view angle.

        Args:
            cq_object: CadQuery Workplane or Shape object
            view: The view angle to render from
            output_path: Optional path to save the image

        Returns:
            PNG image data as bytes
        """
        # Convert to mesh
        mesh = self._cadquery_to_mesh(cq_object)

        # Create plotter
        plotter = pv.Plotter(off_screen=True, window_size=self.resolution)
        plotter.set_background(self.background_color)

        # Add mesh
        plotter.add_mesh(
            mesh,
            color=self.model_color,
            show_edges=self.show_edges,
            edge_color=self.edge_color,
            line_width=self.edge_width,
        )

        # Set camera
        camera_pos, focal_point, up_vector = VIEW_CAMERAS[view]

        # Get mesh bounds and calculate appropriate camera distance
        bounds = mesh.bounds
        max_dim = max(
            bounds[1] - bounds[0],
            bounds[3] - bounds[2],
            bounds[5] - bounds[4],
        )

        # Calculate center of mesh
        center = mesh.center

        # Scale camera position based on model size
        scale = max_dim * 2.5
        scaled_pos = (
            center[0] + camera_pos[0] * scale,
            center[1] + camera_pos[1] * scale,
            center[2] + camera_pos[2] * scale,
        )

        plotter.camera_position = [scaled_pos, center, up_vector]
        plotter.reset_camera()

        # Render to buffer
        plotter.show(auto_close=False)
        img = plotter.screenshot(return_img=True)
        plotter.close()

        # Convert to PNG bytes
        from PIL import Image
        pil_image = Image.fromarray(img)
        buffer = io.BytesIO()
        pil_image.save(buffer, format="PNG")
        png_bytes = buffer.getvalue()

        # Save to file if path provided
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(png_bytes)

        return png_bytes

    def render_views(
        self,
        cq_object: Any,
        views: list[ViewType] | None = None,
        output_dir: Path | None = None,
    ) -> dict[ViewType, bytes]:
        """
        Render a CadQuery object from multiple view angles.

        Args:
            cq_object: CadQuery Workplane or Shape object
            views: List of views to render (default: all views)
            output_dir: Optional directory to save images

        Returns:
            Dictionary mapping view types to PNG image bytes
        """
        if views is None:
            views = list(ViewType)

        results: dict[ViewType, bytes] = {}

        for view in views:
            output_path = None
            if output_dir:
                output_path = output_dir / f"{view.value}.png"

            results[view] = self.render_view(cq_object, view, output_path)

        return results

    def render_to_files(
        self,
        cq_object: Any,
        output_dir: Path,
        views: list[ViewType] | None = None,
    ) -> dict[ViewType, Path]:
        """
        Render views and save to files.

        Args:
            cq_object: CadQuery Workplane or Shape object
            output_dir: Directory to save images
            views: List of views to render (default: all views)

        Returns:
            Dictionary mapping view types to file paths
        """
        if views is None:
            views = list(ViewType)

        output_dir.mkdir(parents=True, exist_ok=True)
        paths: dict[ViewType, Path] = {}

        for view in views:
            output_path = output_dir / f"{view.value}.png"
            self.render_view(cq_object, view, output_path)
            paths[view] = output_path

        return paths


def render_cadquery(
    cq_object: Any,
    output_dir: Path | None = None,
    resolution: tuple[int, int] = (800, 600),
) -> dict[ViewType, bytes]:
    """
    Convenience function to render a CadQuery object from all views.

    Args:
        cq_object: CadQuery Workplane or Shape object
        output_dir: Optional directory to save images
        resolution: Image resolution (width, height)

    Returns:
        Dictionary mapping view types to PNG image bytes
    """
    renderer = PyVistaRenderer(resolution=resolution)
    return renderer.render_views(cq_object, output_dir=output_dir)
