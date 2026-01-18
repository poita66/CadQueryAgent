"""Data models for CadQuery Agent."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any


class ViewType(str, Enum):
    """Camera view types for rendering."""

    FRONT = "front"
    RIGHT = "right"
    TOP = "top"
    ISOMETRIC = "isometric"


class ExportFormat(str, Enum):
    """Supported export formats."""

    STEP = "step"
    STL = "stl"
    OBJ = "obj"
    PNG = "png"
    PYTHON = "py"


@dataclass
class ExecutionResult:
    """Result of executing CadQuery code."""

    success: bool
    result: Any | None = None  # cq.Workplane when successful
    error: str | None = None
    error_line: int | None = None
    execution_time_ms: int = 0

    @property
    def has_result(self) -> bool:
        """Check if execution produced a valid result."""
        return self.success and self.result is not None


@dataclass
class Iteration:
    """A single iteration in the design process."""

    number: int
    code: str
    modification_request: str | None = None  # None for initial generation
    screenshots: dict[ViewType, Path] = field(default_factory=dict)
    error: str | None = None
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def is_initial(self) -> bool:
        """Check if this is the initial iteration."""
        return self.modification_request is None

    @property
    def succeeded(self) -> bool:
        """Check if this iteration succeeded (has screenshots)."""
        return len(self.screenshots) > 0 and self.error is None


@dataclass
class Project:
    """A CadQuery design project."""

    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    original_request: str = ""
    iterations: list[Iteration] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    _viewed_index: int = field(default=-1, repr=False)  # -1 means latest

    @property
    def current_iteration(self) -> Iteration | None:
        """Get the most recent iteration."""
        return self.iterations[-1] if self.iterations else None

    @property
    def viewed_iteration(self) -> Iteration | None:
        """Get the currently viewed iteration."""
        if not self.iterations:
            return None
        idx = self._viewed_index if self._viewed_index >= 0 else len(self.iterations) - 1
        if 0 <= idx < len(self.iterations):
            return self.iterations[idx]
        return self.iterations[-1] if self.iterations else None

    @property
    def viewed_index(self) -> int:
        """Get the index of the currently viewed iteration (0-based)."""
        if not self.iterations:
            return -1
        if self._viewed_index < 0:
            return len(self.iterations) - 1
        return min(self._viewed_index, len(self.iterations) - 1)

    @property
    def is_viewing_latest(self) -> bool:
        """Check if viewing the latest iteration."""
        return self._viewed_index < 0 or self._viewed_index >= len(self.iterations) - 1

    @property
    def current_code(self) -> str:
        """Get the code from the viewed iteration."""
        if self.viewed_iteration:
            return self.viewed_iteration.code
        return ""

    @property
    def current_error(self) -> str | None:
        """Get the error from the viewed iteration."""
        if self.viewed_iteration:
            return self.viewed_iteration.error
        return None

    @property
    def latest_screenshots(self) -> dict[ViewType, Path]:
        """Get screenshots from the viewed iteration (or most recent with screenshots)."""
        viewed = self.viewed_iteration
        if viewed and viewed.screenshots:
            return viewed.screenshots
        # Fallback: find most recent iteration with screenshots before viewed
        idx = self.viewed_index
        for i in range(idx, -1, -1):
            if self.iterations[i].screenshots:
                return self.iterations[i].screenshots
        return {}

    @property
    def iteration_count(self) -> int:
        """Get the number of iterations."""
        return len(self.iterations)

    def view_iteration(self, index: int) -> None:
        """Set which iteration to view (0-based index)."""
        if self.iterations:
            self._viewed_index = max(0, min(index, len(self.iterations) - 1))

    def view_previous(self) -> bool:
        """Navigate to previous iteration. Returns True if moved."""
        if not self.iterations or self.viewed_index <= 0:
            return False
        self._viewed_index = self.viewed_index - 1
        return True

    def view_next(self) -> bool:
        """Navigate to next iteration. Returns True if moved."""
        if not self.iterations or self.viewed_index >= len(self.iterations) - 1:
            return False
        self._viewed_index = self.viewed_index + 1
        return True

    def view_latest(self) -> None:
        """Jump to the latest iteration."""
        self._viewed_index = -1

    def rollback_to_viewed(self) -> None:
        """Rollback to the currently viewed iteration, removing later ones."""
        if self.iterations and not self.is_viewing_latest:
            idx = self.viewed_index
            self.iterations = self.iterations[: idx + 1]
            self._viewed_index = -1  # Now viewing latest
            self.updated_at = datetime.now()

    def rollback_last(self) -> bool:
        """Undo the last iteration, reverting to the previous one.

        Returns:
            True if rollback was successful, False if no iterations to rollback.
        """
        if len(self.iterations) <= 1:
            return False
        self.iterations.pop()
        self._viewed_index = -1  # View the new latest
        self.updated_at = datetime.now()
        return True

    def add_iteration(
        self,
        code: str,
        modification_request: str | None = None,
        screenshots: dict[ViewType, Path] | None = None,
        error: str | None = None,
    ) -> Iteration:
        """Add a new iteration to the project."""
        iteration = Iteration(
            number=len(self.iterations) + 1,
            code=code,
            modification_request=modification_request,
            screenshots=screenshots or {},
            error=error,
        )
        self.iterations.append(iteration)
        self._viewed_index = -1  # Auto-view latest when adding
        self.updated_at = datetime.now()
        return iteration


@dataclass
class LLMMessage:
    """A message to send to the LLM."""

    role: str  # "user" or "assistant"
    content: str
    images: list[bytes] = field(default_factory=list)


@dataclass
class LLMResponse:
    """Response from the LLM."""

    content: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)  # tokens used
    raw_response: Any = None
