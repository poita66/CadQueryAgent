"""Unit tests for LLM prompt templates and parsing."""

import pytest

from cadquery_agent.llm.prompts import (
    build_error_fix_prompt,
    build_evaluation_prompt,
    build_initial_prompt,
    build_iteration_prompt,
    build_requirements_summary,
    extract_code_from_response,
    parse_evaluation_response,
)


class TestBuildInitialPrompt:
    """Tests for build_initial_prompt function."""

    def test_includes_design_request(self):
        prompt = build_initial_prompt("Create a cube")
        assert "Create a cube" in prompt

    def test_includes_result_instruction(self):
        prompt = build_initial_prompt("Make a sphere")
        assert "result" in prompt.lower()


class TestBuildIterationPrompt:
    """Tests for build_iteration_prompt function."""

    def test_includes_original_request(self):
        prompt = build_iteration_prompt(
            original_request="A box",
            current_code="result = cq.Workplane().box(10, 10, 10)",
            modification_request="Add a hole",
        )
        assert "A box" in prompt

    def test_includes_current_code(self):
        code = "result = cq.Workplane().box(10, 10, 10)"
        prompt = build_iteration_prompt(
            original_request="A box",
            current_code=code,
            modification_request="Add a hole",
        )
        assert code in prompt

    def test_includes_modification_request(self):
        prompt = build_iteration_prompt(
            original_request="A box",
            current_code="result = cq.Workplane().box(10, 10, 10)",
            modification_request="Add a hole in the center",
        )
        assert "Add a hole in the center" in prompt


class TestBuildErrorFixPrompt:
    """Tests for build_error_fix_prompt function."""

    def test_includes_failed_code(self):
        code = "result = cq.Workplane().fillet(100)"
        prompt = build_error_fix_prompt(
            original_request="A box",
            failed_code=code,
            error_message="Fillet radius too large",
        )
        assert code in prompt

    def test_includes_error_message(self):
        prompt = build_error_fix_prompt(
            original_request="A box",
            failed_code="result = cq.Workplane().fillet(100)",
            error_message="Fillet radius too large",
        )
        assert "Fillet radius too large" in prompt

    def test_includes_fillet_hints_for_fillet_error(self):
        prompt = build_error_fix_prompt(
            original_request="A box",
            failed_code="result = cq.Workplane().box(10,10,10).fillet(100)",
            error_message="Fillet radius too large",
        )
        assert "FILLET" in prompt.upper() or "radius" in prompt.lower()

    def test_includes_selector_hints_for_empty_selection(self):
        prompt = build_error_fix_prompt(
            original_request="A box",
            failed_code="result = cq.Workplane().box(10,10,10).faces('>Z').edges('|Q')",
            error_message="No objects found for selector",
        )
        assert "selector" in prompt.lower() or "SELECTION" in prompt.upper()


class TestExtractCodeFromResponse:
    """Tests for extract_code_from_response function."""

    def test_returns_plain_code_unchanged(self):
        code = "result = cq.Workplane().box(10, 10, 10)"
        assert extract_code_from_response(code) == code

    def test_removes_python_fence(self):
        response = "```python\nresult = cq.Workplane().box(10, 10, 10)\n```"
        assert extract_code_from_response(response) == "result = cq.Workplane().box(10, 10, 10)"

    def test_removes_generic_fence(self):
        response = "```\nresult = cq.Workplane().box(10, 10, 10)\n```"
        assert extract_code_from_response(response) == "result = cq.Workplane().box(10, 10, 10)"

    def test_strips_whitespace(self):
        response = "  \n  result = cq.Workplane().box(10, 10, 10)  \n  "
        assert extract_code_from_response(response) == "result = cq.Workplane().box(10, 10, 10)"


class TestBuildRequirementsSummary:
    """Tests for build_requirements_summary function."""

    def test_includes_original_request(self):
        summary = build_requirements_summary("A cat scratcher", [])
        assert "cat scratcher" in summary
        assert "REQUIREMENT 1" in summary

    def test_includes_modifications(self):
        summary = build_requirements_summary(
            "A cat scratcher",
            ["Add a ball", "Make the ball bigger"],
        )
        assert "REQUIREMENT 1" in summary
        assert "REQUIREMENT 2" in summary
        assert "REQUIREMENT 3" in summary
        assert "Add a ball" in summary
        assert "Make the ball bigger" in summary

    def test_uses_checkbox_format(self):
        summary = build_requirements_summary("A box", ["Add a hole"])
        assert "[ ]" in summary

    def test_empty_modifications_only_shows_original(self):
        summary = build_requirements_summary("A simple box", [])
        assert "REQUIREMENT 1" in summary
        assert "REQUIREMENT 2" not in summary


class TestParseEvaluationResponse:
    """Tests for parse_evaluation_response function."""

    def test_parses_pass_verdict(self):
        response = """CHECKING REQUIREMENTS:
- REQUIREMENT 1: I see a box → MET

VERDICT: PASS

SUMMARY: All requirements met"""
        result = parse_evaluation_response(response)
        assert result["passed"] is True
        assert "All requirements met" in result["summary"]

    def test_parses_fail_verdict(self):
        response = """CHECKING REQUIREMENTS:
- REQUIREMENT 1: I see a box → MET
- REQUIREMENT 2: No sphere visible → NOT MET

VERDICT: FAIL

SUMMARY: Missing sphere on top

ISSUES:
- Missing: Sphere on top of the post"""
        result = parse_evaluation_response(response)
        assert result["passed"] is False
        assert "sphere" in result["summary"].lower()
        assert len(result["issues"]) == 1

    def test_parses_requirements_with_arrow_format(self):
        response = """CHECKING REQUIREMENTS:
- REQUIREMENT 1: Box visible → MET
- REQUIREMENT 2: No ball → NOT MET
- REQUIREMENT 3: Has fillets → MET

VERDICT: FAIL

SUMMARY: Missing ball"""
        result = parse_evaluation_response(response)
        assert len(result["requirements"]) == 3
        assert result["requirements"][0]["met"] is True
        assert result["requirements"][1]["met"] is False
        assert result["requirements"][2]["met"] is True

    def test_parses_old_format_with_brackets(self):
        response = """PASS

SUMMARY: All good

REQUIREMENTS:
- [MET] Has a plate
- [NOT MET] Missing the ball
- [MET] Has fillets"""
        result = parse_evaluation_response(response)
        assert result["passed"] is True
        assert len(result["requirements"]) == 3
        assert result["requirements"][0]["met"] is True
        assert result["requirements"][1]["met"] is False

    def test_handles_markdown_formatting(self):
        response = """**VERDICT: FAIL**

SUMMARY: Missing features"""
        result = parse_evaluation_response(response)
        assert result["passed"] is False

    def test_handles_verdict_with_asterisks(self):
        response = """CHECKING REQUIREMENTS:
- REQUIREMENT 1: Box visible → MET

**VERDICT**: **PASS**

SUMMARY: Looks good"""
        result = parse_evaluation_response(response)
        assert result["passed"] is True

    def test_preserves_raw_response(self):
        response = "VERDICT: PASS\n\nSUMMARY: OK"
        result = parse_evaluation_response(response)
        assert result["raw"] == response

    def test_default_to_fail_if_no_verdict_found(self):
        response = "Some random text without verdict"
        result = parse_evaluation_response(response)
        assert result["passed"] is False

    def test_parses_issues_list(self):
        response = """VERDICT: FAIL

SUMMARY: Multiple issues

ISSUES:
- Missing: Ball on top
- Missing: Fillets on edges
- Wrong: Post is square not round"""
        result = parse_evaluation_response(response)
        assert len(result["issues"]) == 3
        assert "Ball on top" in result["issues"][0]


class TestBuildEvaluationPrompt:
    """Tests for build_evaluation_prompt function."""

    def test_includes_requirements(self):
        requirements = "[ ] REQUIREMENT 1: A box with a hole"
        prompt = build_evaluation_prompt(
            requirements_summary=requirements,
            current_code="result = cq.Workplane().box(10,10,10)",
        )
        assert "A box with a hole" in prompt

    def test_includes_code(self):
        code = "result = cq.Workplane().box(10,10,10)"
        prompt = build_evaluation_prompt(
            requirements_summary="[ ] REQUIREMENT 1: A box",
            current_code=code,
        )
        assert code in prompt

    def test_mentions_rendered_views(self):
        prompt = build_evaluation_prompt(
            requirements_summary="[ ] REQUIREMENT 1: A box",
            current_code="result = cq.Workplane().box(10,10,10)",
        )
        assert "Front view" in prompt or "front" in prompt.lower()
        assert "isometric" in prompt.lower()
