"""Project storage and persistence."""

import json
import shutil
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from cadquery_agent.models import Iteration, Project, ViewType


class ProjectStorage:
    """Handles saving and loading projects."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or (Path.home() / ".cadquery-agent" / "projects")
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _project_dir(self, project_id: str) -> Path:
        """Get the directory for a project."""
        return self.base_dir / project_id

    def _project_file(self, project_id: str) -> Path:
        """Get the project JSON file path."""
        return self._project_dir(project_id) / "project.json"

    def _screenshots_dir(self, project_id: str) -> Path:
        """Get the screenshots directory for a project."""
        return self._project_dir(project_id) / "screenshots"

    def _iteration_dir(self, project_id: str, iteration_num: int) -> Path:
        """Get the directory for an iteration's screenshots."""
        return self._screenshots_dir(project_id) / f"iteration_{iteration_num:03d}"

    def save(self, project: Project) -> Path:
        """
        Save a project to disk.

        Args:
            project: The project to save

        Returns:
            Path to the saved project directory
        """
        project_dir = self._project_dir(project.id)
        project_dir.mkdir(parents=True, exist_ok=True)

        # Convert project to dict
        data = self._project_to_dict(project)

        # Save JSON
        with open(self._project_file(project.id), "w") as f:
            json.dump(data, f, indent=2, default=str)

        return project_dir

    def load(self, project_id: str) -> Project:
        """
        Load a project from disk.

        Args:
            project_id: The project ID to load

        Returns:
            The loaded project

        Raises:
            FileNotFoundError: If the project doesn't exist
        """
        project_file = self._project_file(project_id)
        if not project_file.exists():
            raise FileNotFoundError(f"Project not found: {project_id}")

        with open(project_file) as f:
            data = json.load(f)

        return self._dict_to_project(data)

    def list_projects(self) -> list[dict[str, Any]]:
        """
        List all saved projects.

        Returns:
            List of project summaries (id, original_request, created_at, iteration_count)
        """
        projects = []
        for project_dir in self.base_dir.iterdir():
            if project_dir.is_dir():
                project_file = project_dir / "project.json"
                if project_file.exists():
                    try:
                        with open(project_file) as f:
                            data = json.load(f)
                        projects.append(
                            {
                                "id": data["id"],
                                "original_request": data["original_request"][:100],
                                "created_at": data["created_at"],
                                "updated_at": data.get("updated_at", data["created_at"]),
                                "iteration_count": len(data.get("iterations", [])),
                            }
                        )
                    except (json.JSONDecodeError, KeyError):
                        continue

        # Sort by updated_at descending
        projects.sort(key=lambda p: p["updated_at"], reverse=True)
        return projects

    def delete(self, project_id: str) -> None:
        """
        Delete a project and all its files.

        Args:
            project_id: The project ID to delete
        """
        project_dir = self._project_dir(project_id)
        if project_dir.exists():
            shutil.rmtree(project_dir)

    def save_screenshots(
        self,
        project_id: str,
        iteration_num: int,
        screenshots: dict[ViewType, bytes],
    ) -> dict[ViewType, Path]:
        """
        Save screenshots for an iteration.

        Args:
            project_id: The project ID
            iteration_num: The iteration number
            screenshots: Dict mapping view types to PNG bytes

        Returns:
            Dict mapping view types to saved file paths
        """
        iteration_dir = self._iteration_dir(project_id, iteration_num)
        iteration_dir.mkdir(parents=True, exist_ok=True)

        paths: dict[ViewType, Path] = {}
        for view_type, data in screenshots.items():
            path = iteration_dir / f"{view_type.value}.png"
            path.write_bytes(data)
            paths[view_type] = path

        return paths

    def get_screenshots(
        self,
        project_id: str,
        iteration_num: int,
    ) -> dict[ViewType, bytes]:
        """
        Load screenshots for an iteration.

        Args:
            project_id: The project ID
            iteration_num: The iteration number

        Returns:
            Dict mapping view types to PNG bytes
        """
        iteration_dir = self._iteration_dir(project_id, iteration_num)
        screenshots: dict[ViewType, bytes] = {}

        for view_type in ViewType:
            path = iteration_dir / f"{view_type.value}.png"
            if path.exists():
                screenshots[view_type] = path.read_bytes()

        return screenshots

    def _project_to_dict(self, project: Project) -> dict[str, Any]:
        """Convert a Project to a JSON-serializable dict."""
        iterations_data = []
        for iteration in project.iterations:
            iter_dict = {
                "number": iteration.number,
                "code": iteration.code,
                "modification_request": iteration.modification_request,
                "screenshots": {k.value: str(v) for k, v in iteration.screenshots.items()},
                "error": iteration.error,
                "timestamp": iteration.timestamp.isoformat(),
            }
            iterations_data.append(iter_dict)

        return {
            "id": project.id,
            "original_request": project.original_request,
            "iterations": iterations_data,
            "created_at": project.created_at.isoformat(),
            "updated_at": project.updated_at.isoformat(),
        }

    def _dict_to_project(self, data: dict[str, Any]) -> Project:
        """Convert a dict back to a Project."""
        iterations = []
        for iter_data in data.get("iterations", []):
            screenshots = {
                ViewType(k): Path(v) for k, v in iter_data.get("screenshots", {}).items()
            }
            iteration = Iteration(
                number=iter_data["number"],
                code=iter_data["code"],
                modification_request=iter_data.get("modification_request"),
                screenshots=screenshots,
                error=iter_data.get("error"),
                timestamp=datetime.fromisoformat(iter_data["timestamp"]),
            )
            iterations.append(iteration)

        return Project(
            id=data["id"],
            original_request=data["original_request"],
            iterations=iterations,
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data.get("updated_at", data["created_at"])),
        )
