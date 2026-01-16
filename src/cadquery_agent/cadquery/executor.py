"""CadQuery code executor with safety sandboxing."""

from __future__ import annotations

import ast
import multiprocessing
import pickle
import sys
import time
import traceback
from dataclasses import dataclass
from typing import Any

# Allowed modules for CadQuery code execution
ALLOWED_MODULES = frozenset(
    {
        "cadquery",
        "cq",
        "math",
        "numpy",
        "np",
    }
)

# Dangerous built-in functions to block
BLOCKED_BUILTINS = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "input",
        "__import__",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
    }
)


@dataclass
class ExecutionResult:
    """Result of executing CadQuery code."""

    success: bool
    result: Any | None = None
    error: str | None = None
    error_line: int | None = None
    execution_time_ms: int = 0
    # Internal: process reference for continue/kill (not serializable)
    _process: Any = None
    _result_queue: Any = None

    @property
    def has_result(self) -> bool:
        """Check if execution produced a valid result."""
        return self.success and self.result is not None

    @property
    def is_timed_out(self) -> bool:
        """Check if execution timed out but process is still running."""
        return self._process is not None and self._process.is_alive()


class ImportValidator(ast.NodeVisitor):
    """AST visitor to validate imports in CadQuery code."""

    def __init__(self) -> None:
        self.violations: list[str] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            module_name = alias.name.split(".")[0]
            if module_name not in ALLOWED_MODULES:
                self.violations.append(
                    f"Line {node.lineno}: Import of '{alias.name}' is not allowed"
                )
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module:
            module_name = node.module.split(".")[0]
            if module_name not in ALLOWED_MODULES:
                self.violations.append(
                    f"Line {node.lineno}: Import from '{node.module}' is not allowed"
                )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        # Check for __import__ calls
        if isinstance(node.func, ast.Name) and node.func.id == "__import__":
            self.violations.append(f"Line {node.lineno}: __import__ is not allowed")
        self.generic_visit(node)


class CadQueryExecutor:
    """Executes CadQuery code safely in an isolated environment."""

    def __init__(
        self,
        timeout_seconds: float = 30.0,
        memory_limit_mb: int = 512,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.memory_limit_mb = memory_limit_mb

    def validate_syntax(self, code: str) -> list[str]:
        """
        Pre-flight syntax and import validation.

        Returns a list of error messages, empty if code is valid.
        """
        errors: list[str] = []

        # Parse the code
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            errors.append(f"Syntax error at line {e.lineno}: {e.msg}")
            return errors

        # Validate imports
        validator = ImportValidator()
        validator.visit(tree)
        errors.extend(validator.violations)

        return errors

    def execute(
        self,
        code: str,
        timeout_override: float | None = None,
    ) -> ExecutionResult:
        """
        Execute CadQuery code in an isolated subprocess.

        Args:
            code: The CadQuery Python code to execute.
                  Must assign result to a variable named 'result'.
            timeout_override: Optional timeout override (for extended waiting).

        Returns:
            ExecutionResult with success status, result object or error details.
        """
        start_time = time.time()
        timeout = timeout_override if timeout_override is not None else self.timeout_seconds

        # Validate syntax first
        validation_errors = self.validate_syntax(code)
        if validation_errors:
            return ExecutionResult(
                success=False,
                error="\n".join(validation_errors),
                execution_time_ms=int((time.time() - start_time) * 1000),
            )

        # Execute in subprocess
        result_queue = multiprocessing.Queue()
        process = multiprocessing.Process(
            target=self._execute_in_subprocess,
            args=(code, result_queue),
        )

        process.start()
        process.join(timeout=timeout)

        if process.is_alive():
            # Return with timed_out flag but don't kill yet
            return ExecutionResult(
                success=False,
                error=f"Execution timed out after {timeout:.0f} seconds",
                execution_time_ms=int((time.time() - start_time) * 1000),
                _process=process,  # Keep process reference for continue/kill
                _result_queue=result_queue,
            )

        # Get result from queue
        if result_queue.empty():
            return ExecutionResult(
                success=False,
                error="Execution failed without producing a result",
                execution_time_ms=int((time.time() - start_time) * 1000),
            )

        result_data = result_queue.get()
        execution_time_ms = int((time.time() - start_time) * 1000)

        if result_data.get("success"):
            # Deserialize the result
            try:
                result_obj = pickle.loads(result_data["result_pickle"])
                return ExecutionResult(
                    success=True,
                    result=result_obj,
                    execution_time_ms=execution_time_ms,
                )
            except Exception as e:
                return ExecutionResult(
                    success=False,
                    error=f"Failed to deserialize result: {e}",
                    execution_time_ms=execution_time_ms,
                )
        else:
            return ExecutionResult(
                success=False,
                error=result_data.get("error", "Unknown error"),
                error_line=result_data.get("error_line"),
                execution_time_ms=execution_time_ms,
            )

    def continue_waiting(
        self,
        result: ExecutionResult,
        additional_seconds: float = 30.0,
    ) -> ExecutionResult:
        """
        Continue waiting for a timed-out execution.

        Args:
            result: The ExecutionResult with timed_out status.
            additional_seconds: Additional time to wait.

        Returns:
            Updated ExecutionResult.
        """
        process = getattr(result, "_process", None)
        result_queue = getattr(result, "_result_queue", None)

        if not process or not process.is_alive():
            return result  # Already finished or killed

        start_time = time.time()
        process.join(timeout=additional_seconds)

        if process.is_alive():
            # Still running, return updated timeout result
            total_time = result.execution_time_ms + int((time.time() - start_time) * 1000)
            return ExecutionResult(
                success=False,
                error=f"Execution still running after {total_time / 1000:.0f} seconds",
                execution_time_ms=total_time,
                _process=process,
                _result_queue=result_queue,
            )

        # Process finished
        total_time = result.execution_time_ms + int((time.time() - start_time) * 1000)

        if result_queue.empty():
            return ExecutionResult(
                success=False,
                error="Execution failed without producing a result",
                execution_time_ms=total_time,
            )

        result_data = result_queue.get()

        if result_data.get("success"):
            try:
                result_obj = pickle.loads(result_data["result_pickle"])
                return ExecutionResult(
                    success=True,
                    result=result_obj,
                    execution_time_ms=total_time,
                )
            except Exception as e:
                return ExecutionResult(
                    success=False,
                    error=f"Failed to deserialize result: {e}",
                    execution_time_ms=total_time,
                )
        else:
            return ExecutionResult(
                success=False,
                error=result_data.get("error", "Unknown error"),
                error_line=result_data.get("error_line"),
                execution_time_ms=total_time,
            )

    @staticmethod
    def kill_execution(result: ExecutionResult) -> None:
        """Kill a running execution process."""
        process = getattr(result, "_process", None)
        if process and process.is_alive():
            process.terminate()
            process.join(timeout=1.0)
            if process.is_alive():
                process.kill()

    @staticmethod
    def _execute_in_subprocess(
        code: str,
        result_queue: Any,
    ) -> None:
        """Execute code in subprocess with restricted namespace."""
        try:
            import math

            import cadquery as cq
            import numpy as np

            # Pre-loaded modules for the namespace
            allowed_modules = {
                "cq": cq,
                "cadquery": cq,
                "math": math,
                "np": np,
                "numpy": np,
            }

            # Custom __import__ that only allows pre-approved modules
            def safe_import(name: str, *args: Any, **kwargs: Any) -> Any:
                base_module = name.split(".")[0]
                if base_module in allowed_modules:
                    return allowed_modules[base_module]
                raise ImportError(f"Import of '{name}' is not allowed")

            # Create restricted namespace
            safe_namespace: dict[str, Any] = {
                **allowed_modules,
                # Safe math functions
                "sin": math.sin,
                "cos": math.cos,
                "tan": math.tan,
                "sqrt": math.sqrt,
                "pi": math.pi,
                "radians": math.radians,
                "degrees": math.degrees,
            }

            # Build safe builtins with our custom __import__
            builtins_dict = __builtins__ if isinstance(__builtins__, dict) else vars(__builtins__)
            safe_builtins = {
                k: v
                for k, v in builtins_dict.items()
                if k not in BLOCKED_BUILTINS and not k.startswith("_")
            }
            safe_builtins["__import__"] = safe_import
            safe_namespace["__builtins__"] = safe_builtins

            # Execute the code
            exec(code, safe_namespace)

            # Check for result
            if "result" not in safe_namespace:
                result_queue.put(
                    {
                        "success": False,
                        "error": "Code must assign output to a variable named 'result'",
                    }
                )
                return

            result = safe_namespace["result"]

            # Verify it's a valid CadQuery result type
            # Supported: single Workplane or Assembly
            if hasattr(result, "objects") and hasattr(result, "add"):
                # cq.Assembly has 'objects' dict and 'add' method
                pass  # Valid Assembly
            elif hasattr(result, "val"):
                pass  # Single Workplane
            else:
                result_type = type(result).__name__
                result_queue.put(
                    {
                        "success": False,
                        "error": (
                            f"Result must be a cq.Workplane or cq.Assembly, got {result_type}"
                        ),
                    }
                )
                return

            # Serialize the result
            result_pickle = pickle.dumps(result)
            result_queue.put(
                {
                    "success": True,
                    "result_pickle": result_pickle,
                }
            )

        except Exception as e:
            # Extract line number if available
            error_line = None
            tb = traceback.extract_tb(sys.exc_info()[2])
            for frame in reversed(tb):
                if frame.filename == "<string>":
                    error_line = frame.lineno
                    break

            result_queue.put(
                {
                    "success": False,
                    "error": f"{type(e).__name__}: {e}",
                    "error_line": error_line,
                }
            )


def execute_cadquery(code: str, timeout: float = 30.0) -> ExecutionResult:
    """Convenience function to execute CadQuery code."""
    executor = CadQueryExecutor(timeout_seconds=timeout)
    return executor.execute(code)
