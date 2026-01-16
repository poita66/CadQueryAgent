"""PyVista-based renderer for CadQuery models."""

import io
import tempfile
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
import pyvista as pv


class ViewType(str, Enum):
    """Camera view types for rendering."""

    FRONT = "front"
    RIGHT = "right"
    TOP = "top"
    ISOMETRIC = "isometric"


# Camera positions for each view type (position, focal_point, up_vector)
VIEW_CAMERAS: dict[
    ViewType,
    tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
] = {
    ViewType.FRONT: ((0, -1, 0), (0, 0, 0), (0, 0, 1)),
    ViewType.RIGHT: ((1, 0, 0), (0, 0, 0), (0, 0, 1)),
    ViewType.TOP: ((0, 0, 1), (0, 0, 0), (0, 1, 0)),
    ViewType.ISOMETRIC: ((1, -1, 1), (0, 0, 0), (0, 0, 1)),
}


class PyVistaRenderer:
    """Renders CadQuery models to images using PyVista."""

    def __init__(
        self,
        resolution: tuple[int, int] = (600, 600),  # Square for correct aspect ratio
        background_color: str = "white",
        edge_color: str = "black",
        model_color: str = "#4a90d9",
        show_edges: bool = True,
        edge_width: float = 2.0,
    ) -> None:
        self.resolution = resolution
        self.background_color = background_color
        self.edge_color = edge_color
        self.model_color = model_color
        self.show_edges = show_edges
        self.edge_width = edge_width

        # Enable off-screen rendering
        pv.OFF_SCREEN = True

    def _extract_shapes(self, cq_object: Any) -> list[Any]:
        """
        Normalize input to a list of shapes for rendering.

        Handles:
        - Single Workplane → [workplane]
        - cq.Assembly → convert to compound
        """
        if hasattr(cq_object, "toCompound"):
            # cq.Assembly - convert to single compound for efficient rendering
            try:
                compound = cq_object.toCompound()
                return [compound]
            except Exception:
                return [cq_object]
        else:
            return [cq_object]

    def _get_occ_shape(self, cq_object: Any) -> Any:
        """
        Extract the underlying OCC shape from various CadQuery object types.

        Handles Workplane, Shape, Compound, and raw OCC shapes.
        """
        # Try .val() first (works for Workplane with single solid)
        if hasattr(cq_object, "val"):
            try:
                shape = cq_object.val()
            except (ValueError, StopIteration):
                # Workplane might be empty or have issues
                raise ValueError("Workplane has no geometry")
        else:
            shape = cq_object

        # Get the wrapped OCC shape
        return shape.wrapped if hasattr(shape, "wrapped") else shape

    def _cadquery_to_mesh(self, cq_object: Any) -> pv.PolyData:
        """Convert a CadQuery object to a PyVista mesh using OCC tessellation."""
        try:
            # Get the underlying OCC shape
            occ_shape = self._get_occ_shape(cq_object)

            # Use OCC's incremental mesh tessellation
            from OCP.BRepMesh import BRepMesh_IncrementalMesh
            from OCP.TopLoc import TopLoc_Location
            from OCP.BRep import BRep_Tool
            from OCP.TopAbs import TopAbs_FACE
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopoDS import TopoDS

            # Tessellate with fine parameters
            mesh_algo = BRepMesh_IncrementalMesh(
                occ_shape,
                0.01,  # Linear deflection (mm)
                False,  # Relative deflection flag
                0.1,  # Angular deflection (radians, ~6 degrees)
                False,  # In parallel
            )
            mesh_algo.Perform()

            # Extract triangles from all faces
            all_vertices = []
            all_faces = []
            vertex_offset = 0

            explorer = TopExp_Explorer(occ_shape, TopAbs_FACE)
            while explorer.More():
                face = TopoDS.Face_s(explorer.Current())
                explorer.Next()

                location = TopLoc_Location()
                triangulation = BRep_Tool.Triangulation_s(face, location)

                if triangulation is None:
                    continue

                # Get transformation
                transform = location.Transformation()

                # Get vertices
                n_nodes = triangulation.NbNodes()
                for i in range(1, n_nodes + 1):
                    node = triangulation.Node(i)
                    # Apply transformation
                    transformed = node.Transformed(transform)
                    all_vertices.append([transformed.X(), transformed.Y(), transformed.Z()])

                # Get triangles
                n_triangles = triangulation.NbTriangles()
                for i in range(1, n_triangles + 1):
                    tri = triangulation.Triangle(i)
                    n1, n2, n3 = tri.Get()
                    # OCC uses 1-based indexing, PyVista uses 0-based
                    # Also need to adjust for face orientation
                    if face.Orientation() == 1:  # TopAbs_REVERSED
                        all_faces.append(
                            [
                                3,
                                vertex_offset + n1 - 1,
                                vertex_offset + n3 - 1,
                                vertex_offset + n2 - 1,
                            ]
                        )
                    else:
                        all_faces.append(
                            [
                                3,
                                vertex_offset + n1 - 1,
                                vertex_offset + n2 - 1,
                                vertex_offset + n3 - 1,
                            ]
                        )

                vertex_offset += n_nodes

            # Create PyVista mesh
            import numpy as np

            vertices = np.array(all_vertices)
            faces = np.hstack(all_faces)
            mesh = pv.PolyData(vertices, faces=faces)
            mesh.compute_normals(inplace=True)
            return mesh

        except Exception as e:
            # Fallback to STL export if OCC tessellation fails
            print(f"OCC tessellation failed: {e}, falling back to STL")
            with tempfile.NamedTemporaryFile(suffix=".stl", delete=False) as f:
                temp_path = f.name

            try:
                import cadquery as cq

                cq.exporters.export(
                    cq_object,
                    temp_path,
                    exportType="STL",
                    tolerance=0.001,
                    angularTolerance=0.02,
                )
                mesh = pv.read(temp_path)
                mesh.compute_normals(inplace=True)
                return mesh
            finally:
                Path(temp_path).unlink(missing_ok=True)

    def _extract_topological_edges(self, cq_object: Any) -> pv.PolyData | None:
        """
        Extract actual CAD edges from the CadQuery object's topology.

        This gives us the real geometric edges (BREP edges) rather than
        mesh triangulation edges, resulting in clean edge rendering.

        Only includes edges where adjacent faces meet at a significant angle
        (not smooth/tangent edges or internal seam edges).
        """
        try:
            import math

            # Get the underlying OCC shape
            try:
                occ_shape = self._get_occ_shape(cq_object)
            except (ValueError, AttributeError):
                return None

            # Import OCC modules
            from OCP.BRep import BRep_Tool
            from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
            from OCP.GCPnts import GCPnts_UniformDeflection
            from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
            from OCP.TopExp import TopExp, TopExp_Explorer
            from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

            # Build a map of edges to their adjacent faces
            edge_face_map = TopTools_IndexedDataMapOfShapeListOfShape()
            TopExp.MapShapesAndAncestors_s(occ_shape, TopAbs_EDGE, TopAbs_FACE, edge_face_map)

            # Discretize each edge into points
            all_points = []
            all_lines = []
            point_offset = 0

            # Iterate over all edges (using IndexedMapOfShape to avoid duplicates)
            from OCP.TopoDS import TopoDS
            from OCP.TopTools import TopTools_IndexedMapOfShape

            edge_map = TopTools_IndexedMapOfShape()
            TopExp.MapShapes_s(occ_shape, TopAbs_EDGE, edge_map)

            for i in range(1, edge_map.Extent() + 1):
                occ_edge_shape = edge_map.FindKey(i)
                occ_edge = TopoDS.Edge_s(occ_edge_shape)  # Cast to Edge type

                # Check if this edge should be included (not a smooth/tangent edge)
                should_include = False

                # Get adjacent faces for this edge
                if edge_face_map.Contains(occ_edge_shape):
                    face_list = edge_face_map.FindFromKey(occ_edge_shape)
                    if face_list.Size() >= 2:
                        # Get first and last faces from the list
                        # Need to cast from TopoDS_Shape to TopoDS_Face
                        face1 = TopoDS.Face_s(face_list.First())
                        face2 = TopoDS.Face_s(face_list.Last())

                        # Get a point on the edge to evaluate face normals AT the edge
                        try:
                            curve = BRepAdaptor_Curve(occ_edge)
                            mid_param = (curve.FirstParameter() + curve.LastParameter()) / 2
                            mid_point = curve.Value(mid_param)

                            from OCP.gp import gp_Pnt, gp_Vec, gp_Pnt2d
                            from OCP.BRepClass import BRepClass_FaceClassifier
                            from OCP.GeomLProp import GeomLProp_SLProps
                            from OCP.ShapeAnalysis import ShapeAnalysis_Surface

                            # Project the edge midpoint onto each face to get UV coords
                            # and evaluate surface normal AT that point
                            def get_normal_at_point(face, point):
                                """Get surface normal at a point on the face."""
                                surf = BRepAdaptor_Surface(face)
                                # Get underlying Geom_Surface
                                geom_surf = BRep_Tool.Surface_s(face)
                                # Create surface analysis tool
                                sas = ShapeAnalysis_Surface(geom_surf)
                                # Find UV coordinates for the 3D point
                                uv = sas.ValueOfUV(point, 0.01)  # tolerance
                                u, v = uv.X(), uv.Y()
                                # Evaluate surface properties at UV
                                props = GeomLProp_SLProps(geom_surf, u, v, 1, 0.01)
                                if props.IsNormalDefined():
                                    normal = props.Normal()
                                    return gp_Vec(normal.X(), normal.Y(), normal.Z())
                                return None

                            n1 = get_normal_at_point(face1, mid_point)
                            n2 = get_normal_at_point(face2, mid_point)

                            if n1 is not None and n2 is not None:
                                mag1, mag2 = n1.Magnitude(), n2.Magnitude()
                                if mag1 > 1e-10 and mag2 > 1e-10:
                                    n1.Normalize()
                                    n2.Normalize()

                                    # Calculate angle between normals
                                    dot = n1.Dot(n2)
                                    dot = max(-1.0, min(1.0, dot))  # Clamp for numerical stability
                                    angle_rad = math.acos(abs(dot))
                                    angle_deg = math.degrees(angle_rad)

                                    # Include edge if faces meet at > 10 degrees
                                    # (skip smooth tangent transitions like fillet seams)
                                    if angle_deg > 10:
                                        should_include = True
                            else:
                                # Couldn't get normals, include by default
                                should_include = True
                        except Exception:
                            # If we can't determine the angle, include the edge
                            should_include = True
                    elif face_list.Size() == 1:
                        # Boundary edge (only one adjacent face) - always include
                        should_include = True
                else:
                    # No face information, include by default
                    should_include = True

                if not should_include:
                    continue

                # Discretize the edge into points
                try:
                    curve = BRepAdaptor_Curve(occ_edge)
                    discretizer = GCPnts_UniformDeflection(curve, 0.01)  # 0.01mm deflection

                    if discretizer.IsDone():
                        n_points = discretizer.NbPoints()
                        if n_points >= 2:
                            edge_points = []
                            for i in range(1, n_points + 1):
                                pnt = discretizer.Value(i)
                                edge_points.append([pnt.X(), pnt.Y(), pnt.Z()])

                            # Add points and create line segments
                            for pt in edge_points:
                                all_points.append(pt)

                            # Create line connectivity for this edge
                            for i in range(len(edge_points) - 1):
                                all_lines.append([2, point_offset + i, point_offset + i + 1])

                            point_offset += len(edge_points)
                except Exception:
                    # Fallback: try to get edge endpoints only
                    try:
                        v1 = TopExp.FirstVertex_s(occ_edge)
                        v2 = TopExp.LastVertex_s(occ_edge)
                        p1 = BRep_Tool.Pnt_s(v1)
                        p2 = BRep_Tool.Pnt_s(v2)

                        all_points.append([p1.X(), p1.Y(), p1.Z()])
                        all_points.append([p2.X(), p2.Y(), p2.Z()])
                        all_lines.append([2, point_offset, point_offset + 1])
                        point_offset += 2
                    except Exception:
                        continue

            if not all_points or not all_lines:
                return None

            # Create PyVista PolyData for the edges
            points = np.array(all_points)
            lines = np.hstack(all_lines)

            edge_mesh = pv.PolyData(points, lines=lines)
            return edge_mesh

        except Exception as e:
            # If topological edge extraction fails, return None
            # The renderer will fall back to feature edge extraction
            print(f"Topological edge extraction failed: {e}")
            return None

    def render_view(
        self,
        cq_object: Any,
        view: ViewType,
        output_path: Path | None = None,
    ) -> bytes:
        """
        Render a CadQuery object from a specific view angle.

        Args:
            cq_object: CadQuery Workplane or Assembly
            view: The view angle to render from
            output_path: Optional path to save the image

        Returns:
            PNG image data as bytes
        """
        # Extract shape (handles Workplane or Assembly)
        shapes = self._extract_shapes(cq_object)

        # Convert to mesh
        mesh = self._cadquery_to_mesh(shapes[0])

        # Create plotter
        plotter = pv.Plotter(off_screen=True, window_size=self.resolution)
        plotter.set_background(self.background_color)

        # Add solid mesh without mesh edges using PBR for better quality
        plotter.add_mesh(
            mesh,
            color=self.model_color,
            show_edges=False,  # Don't show triangulation edges
            smooth_shading=True,  # Smooth shading for better appearance
            pbr=True,  # Physically-based rendering for more realistic look
            metallic=0.1,
            roughness=0.3,
        )

        # Add ambient lighting to reduce harsh shadows that reveal mesh structure
        plotter.enable_lightkit()

        # Add topological edges (real CAD edges, not mesh triangulation)
        if self.show_edges:
            # Extract edges from shape
            topo_edges = self._extract_topological_edges(shapes[0])

            if topo_edges is not None and topo_edges.n_points > 0:
                # Use actual CAD topology edges
                plotter.add_mesh(
                    topo_edges,
                    color=self.edge_color,
                    line_width=self.edge_width,
                    render_lines_as_tubes=False,
                )
            else:
                # Fallback to feature edge extraction from mesh
                # Use a high angle to only capture truly sharp edges
                feature_edges = mesh.extract_feature_edges(
                    feature_angle=70,
                    boundary_edges=True,
                    non_manifold_edges=False,
                    manifold_edges=False,
                    feature_edges=True,
                )
                if feature_edges.n_points > 0:
                    plotter.add_mesh(
                        feature_edges,
                        color=self.edge_color,
                        line_width=self.edge_width,
                        render_lines_as_tubes=False,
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

        # Scale camera position based on model size (use 3.5 for more padding)
        scale = max_dim * 3.5
        scaled_pos = (
            center[0] + camera_pos[0] * scale,
            center[1] + camera_pos[1] * scale,
            center[2] + camera_pos[2] * scale,
        )

        plotter.camera_position = [scaled_pos, center, up_vector]

        # Use orthographic (parallel) projection for technical drawing style
        plotter.camera.parallel_projection = True

        plotter.reset_camera()

        # Set parallel scale for orthographic projection (controls zoom level)
        # Use the maximum dimension with some padding
        plotter.camera.parallel_scale = max_dim * 0.7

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
