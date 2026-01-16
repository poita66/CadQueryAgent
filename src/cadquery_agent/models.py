"""Data models for CadQuery Agent."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any
import uuid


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

    @property
    def current_iteration(self) -> Iteration | None:
        """Get the most recent iteration."""
        return self.iterations[-1] if self.iterations else None

    @property
    def current_code(self) -> str:
        """Get the code from the most recent iteration."""
        if self.current_iteration:
            return self.current_iteration.code
        return ""

    @property
    def latest_screenshots(self) -> dict[ViewType, Path]:
        """Get screenshots from the most recent successful iteration."""
        for iteration in reversed(self.iterations):
            if iteration.screenshots:
                return iteration.screenshots
        return {}

    @property
    def iteration_count(self) -> int:
        """Get the number of iterations."""
        return len(self.iterations)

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
