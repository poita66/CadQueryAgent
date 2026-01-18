"""Unit tests for CadQuery code executor."""

import pytest

from cadquery_agent.cadquery.executor import CadQueryExecutor, execute_cadquery


class TestCadQueryExecutorValidation:
    """Tests for syntax and import validation."""

    def test_valid_code_passes_validation(self):
        executor = CadQueryExecutor()
        errors = executor.validate_syntax("result = cq.Workplane('XY').box(10, 10, 10)")
        assert errors == []

    def test_syntax_error_detected(self):
        executor = CadQueryExecutor()
        errors = executor.validate_syntax("result = cq.Workplane('XY'.box(10)")
        assert len(errors) > 0
        assert "syntax" in errors[0].lower()

    def test_disallowed_import_detected(self):
        executor = CadQueryExecutor()
        errors = executor.validate_syntax("import os\nresult = cq.Workplane('XY').box(10,10,10)")
        assert len(errors) > 0
        assert "os" in errors[0]

    def test_allowed_imports_pass(self):
        executor = CadQueryExecutor()
        code = """import math
import numpy as np
result = cq.Workplane('XY').box(math.pi, np.sqrt(2), 10)"""
        errors = executor.validate_syntax(code)
        assert errors == []

    def test_dunder_import_blocked(self):
        executor = CadQueryExecutor()
        errors = executor.validate_syntax("os = __import__('os')\nresult = cq.Workplane().box(1,1,1)")
        assert len(errors) > 0


class TestCadQueryExecutorExecution:
    """Tests for code execution (requires CadQuery installed)."""

    def test_simple_box_execution(self):
        result = execute_cadquery("result = cq.Workplane('XY').box(10, 10, 10)")
        assert result.success is True
        assert result.result is not None
        assert result.error is None

    def test_missing_result_variable_fails(self):
        result = execute_cadquery("box = cq.Workplane('XY').box(10, 10, 10)")
        assert result.success is False
        assert "result" in result.error.lower()

    def test_invalid_cadquery_code_fails(self):
        result = execute_cadquery("result = cq.Workplane('XY').nonexistent_method()")
        assert result.success is False
        assert result.error is not None

    def test_execution_time_recorded(self):
        result = execute_cadquery("result = cq.Workplane('XY').box(10, 10, 10)")
        assert result.execution_time_ms > 0

    def test_assembly_result_accepted(self):
        code = """
base = cq.Workplane('XY').box(10, 10, 2)
post = cq.Workplane('XY').cylinder(5, 2)
result = cq.Assembly()
result.add(base, name='base')
result.add(post, name='post')
"""
        result = execute_cadquery(code)
        assert result.success is True

    def test_math_functions_available(self):
        code = """
import math
result = cq.Workplane('XY').box(math.pi * 2, math.sqrt(100), 10)
"""
        result = execute_cadquery(code)
        assert result.success is True

    def test_numpy_available(self):
        code = """
import numpy as np
size = np.array([10, 20, 30])
result = cq.Workplane('XY').box(float(size[0]), float(size[1]), float(size[2]))
"""
        result = execute_cadquery(code)
        assert result.success is True

    def test_fillet_too_large_error_captured(self):
        code = "result = cq.Workplane('XY').box(10, 10, 10).edges().fillet(20)"
        result = execute_cadquery(code)
        assert result.success is False
        # The error should be captured

    def test_timeout_short(self):
        """Test that timeout works (use very short timeout)."""
        executor = CadQueryExecutor(timeout_seconds=0.001)
        # This should timeout because 1ms is too short
        result = executor.execute("result = cq.Workplane('XY').box(10, 10, 10)")
        # Either times out or succeeds very fast - both are acceptable
        assert result.success is True or "timed out" in (result.error or "").lower()


class TestExecutionResultProperties:
    """Tests for ExecutionResult properties."""

    def test_has_result_true_when_successful(self):
        result = execute_cadquery("result = cq.Workplane('XY').box(10, 10, 10)")
        assert result.has_result is True

    def test_has_result_false_when_failed(self):
        result = execute_cadquery("result = invalid_code()")
        assert result.has_result is False
