"""Integration tests for CadQuery code generation.

These tests verify that the LLM generates valid, executable CadQuery code
for various design prompts.

Run with: pytest tests/test_code_generation.py -v

Note: Some tests use @llm_stochastic decorator to handle LLM non-determinism.
These tests run multiple times and pass if a minimum percentage succeed.
"""

import os

import pytest

from cadquery_agent.cadquery.executor import execute_cadquery
from cadquery_agent.llm.client import LLMMessage
from cadquery_agent.llm.prompts import (
    SYSTEM_PROMPT,
    build_initial_prompt,
    build_iteration_prompt,
    extract_code_from_response,
)

from .conftest import llm_stochastic


# Skip all tests if no API key
pytestmark = pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="OPENAI_API_KEY not set",
)


# llm_client fixture is now defined in conftest.py


async def generate_and_execute(llm_client, prompt: str) -> tuple[str, any]:
    """Generate code from prompt and execute it."""
    message = LLMMessage(role="user", content=build_initial_prompt(prompt))
    response = await llm_client.generate(SYSTEM_PROMPT, [message])
    code = extract_code_from_response(response.content)
    result = execute_cadquery(code, timeout=30.0)
    return code, result


class TestSimpleShapes:
    """Test generation of simple geometric shapes."""

    async def test_generates_valid_box(self, llm_client):
        """Test that a simple box request generates valid code."""
        code, result = await generate_and_execute(llm_client, "A 20mm cube")

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"
        assert result.result is not None

    async def test_generates_valid_cylinder(self, llm_client):
        """Test that a cylinder request generates valid code."""
        code, result = await generate_and_execute(
            llm_client, "A cylinder with 30mm diameter and 50mm height"
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

    async def test_generates_valid_sphere(self, llm_client):
        """Test that a sphere request generates valid code."""
        code, result = await generate_and_execute(
            llm_client, "A sphere with 25mm radius"
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

    async def test_box_with_hole(self, llm_client):
        """Test generating a box with a hole through it."""
        code, result = await generate_and_execute(
            llm_client, "A 30mm cube with a 10mm diameter hole through the center"
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

    async def test_box_with_fillets(self, llm_client):
        """Test generating a box with filleted edges."""
        code, result = await generate_and_execute(
            llm_client, "A 40x30x20mm box with 3mm fillets on all edges"
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"


class TestComplexParts:
    """Test generation of more complex mechanical parts."""

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_plate_with_countersunk_holes(self, llm_client):
        """Test generating a plate with countersunk screw holes."""
        code, result = await generate_and_execute(
            llm_client,
            "A 100x80x5mm mounting plate with four 6mm countersunk screw holes "
            "near the corners",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_bracket_shape(self, llm_client):
        """Test generating an L-bracket."""
        code, result = await generate_and_execute(
            llm_client,
            "An L-shaped bracket with 50mm arms, 20mm width, and 5mm thickness",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_enclosure_box(self, llm_client):
        """Test generating a hollow enclosure."""
        code, result = await generate_and_execute(
            llm_client,
            "A hollow rectangular enclosure 60x40x30mm with 3mm wall thickness, "
            "open on top",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"


class TestUnionVsAssembly:
    """Test that the LLM correctly uses union for single objects."""

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_fused_object_uses_union(self, llm_client):
        """Test that a single fused object uses union, not Assembly."""
        code, result = await generate_and_execute(
            llm_client,
            "A base plate 50x50x5mm with a cylindrical post 20mm diameter and "
            "60mm tall in the center, all as ONE solid piece",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

        # Check that union is used, not Assembly (for single fused objects)
        code_lower = code.lower()
        if "assembly" in code_lower:
            # If Assembly is used, it's wrong for a single fused piece
            pytest.fail(
                f"Code uses Assembly for a single fused object. "
                f"Should use .union() instead.\nCode:\n{code}"
            )

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_separate_parts_can_use_assembly(self, llm_client):
        """Test that truly separate parts can use Assembly."""
        code, result = await generate_and_execute(
            llm_client,
            "A bolt (cylinder with hex head) and a separate nut as two "
            "SEPARATE parts that don't touch",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"
        # Assembly is acceptable here since parts are separate


class TestRealWorldParts:
    """Test generation of real-world inspired parts from user history."""

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_cat_scratcher_base(self, llm_client):
        """Test generating a cat scratcher with plate and post."""
        code, result = await generate_and_execute(
            llm_client,
            "A cat scratcher with a 40x40x5mm base plate and a cylindrical "
            "post 20mm diameter, 100mm tall, centered on the plate, with a "
            "sphere on top bigger than the post diameter. All as one solid.",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

        # Verify union is used
        assert "union" in code.lower(), (
            f"Expected .union() for fused solid. Code:\n{code}"
        )

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_wall_mount_plate(self, llm_client):
        """Test generating a wall mounting plate with countersunk holes."""
        code, result = await generate_and_execute(
            llm_client,
            "A wall mounting plate 120x80x8mm with four M6 countersunk screw "
            "holes positioned 10mm from each corner",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_simple_hinge_plate(self, llm_client):
        """Test generating a simple hinge plate."""
        code, result = await generate_and_execute(
            llm_client,
            "A rectangular plate 60x40x4mm with a 10mm diameter hinge hole "
            "centered on one of the short edges",
        )

        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"


class TestModifications:
    """Test that modifications to existing code work correctly."""

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_add_hole_to_existing_box(self, llm_client):
        """Test modifying a box to add a hole."""
        original_code = "result = cq.Workplane('XY').box(30, 30, 10)"

        prompt = build_iteration_prompt(
            original_request="A 30mm square plate 10mm thick",
            current_code=original_code,
            modification_request="Add a 8mm hole through the center",
        )

        message = LLMMessage(role="user", content=prompt)
        response = await llm_client.generate(SYSTEM_PROMPT, [message])
        code = extract_code_from_response(response.content)
        result = execute_cadquery(code, timeout=30.0)

        assert result.success, f"Modified code failed: {result.error}\nCode:\n{code}"
        assert "hole" in code.lower(), f"Expected hole in code. Code:\n{code}"

    @llm_stochastic(runs=3, min_success_rate=0.66)
    async def test_add_fillets_to_existing_box(self, llm_client):
        """Test modifying a box to add fillets."""
        original_code = "result = cq.Workplane('XY').box(20, 20, 20)"

        prompt = build_iteration_prompt(
            original_request="A 20mm cube",
            current_code=original_code,
            modification_request="Add 2mm fillets to all vertical edges",
        )

        message = LLMMessage(role="user", content=prompt)
        response = await llm_client.generate(SYSTEM_PROMPT, [message])
        code = extract_code_from_response(response.content)
        result = execute_cadquery(code, timeout=30.0)

        assert result.success, f"Modified code failed: {result.error}\nCode:\n{code}"
        assert "fillet" in code.lower(), f"Expected fillet in code. Code:\n{code}"


class TestEdgeCases:
    """Test edge cases and potential failure modes."""

    async def test_handles_ambiguous_dimensions(self, llm_client):
        """Test that ambiguous requests still produce valid code."""
        code, result = await generate_and_execute(
            llm_client, "A small box"
        )

        # Should still produce valid code even with vague request
        assert result.success, f"Code failed to execute: {result.error}\nCode:\n{code}"

    async def test_fillet_radius_not_too_large(self, llm_client):
        """Test that generated fillets don't exceed geometry limits."""
        code, result = await generate_and_execute(
            llm_client, "A 10x10x10mm cube with the largest possible fillet on all edges"
        )

        # LLM should know fillet must be < half the smallest edge
        assert result.success, (
            f"Fillet too large or other error: {result.error}\nCode:\n{code}"
        )
