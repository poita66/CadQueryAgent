"""Integration tests for LLM-based evaluation using devstral-small.

These tests require:
- OPENAI_API_KEY environment variable set
- Network access to Mistral API

Run with: pytest tests/test_evaluation_integration.py -v
"""

import os
from pathlib import Path

import pytest

from cadquery_agent.llm.client import LLMMessage, create_llm_client
from cadquery_agent.llm.prompts import (
    EVALUATION_SYSTEM_PROMPT,
    build_evaluation_prompt,
    build_requirements_summary,
    parse_evaluation_response,
)


# Skip all tests if no API key
pytestmark = pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="OPENAI_API_KEY not set",
)


@pytest.fixture
def llm_client():
    """Create LLM client configured for devstral-small."""
    return create_llm_client(
        provider="openai",
        model="devstral-small-latest",
        api_key=os.environ.get("OPENAI_API_KEY"),
        base_url="https://api.mistral.ai/v1",
    )


@pytest.fixture
def cat_scratcher_screenshots():
    """Load cat scratcher iteration 10 screenshots (plate + post, no ball)."""
    project_dir = Path.home() / ".cadquery-agent/projects/f3643d49/screenshots/iteration_010"
    if not project_dir.exists():
        pytest.skip("Cat scratcher project screenshots not available")

    screenshots = {}
    for view in ["front", "right", "top", "isometric"]:
        path = project_dir / f"{view}.png"
        if path.exists():
            screenshots[view] = path.read_bytes()

    if len(screenshots) < 4:
        pytest.skip("Not all screenshots available")

    return screenshots


@pytest.fixture
def good_cat_scratcher_screenshots():
    """Load cat scratcher iteration 3 screenshots (plate + post + ball)."""
    project_dir = Path.home() / ".cadquery-agent/projects/f3643d49/screenshots/iteration_003"
    if not project_dir.exists():
        pytest.skip("Cat scratcher project screenshots not available")

    screenshots = {}
    for view in ["front", "right", "top", "isometric"]:
        path = project_dir / f"{view}.png"
        if path.exists():
            screenshots[view] = path.read_bytes()

    if len(screenshots) < 4:
        pytest.skip("Not all screenshots available")

    return screenshots


class TestEvaluationWithMissingFeatures:
    """Test that evaluation correctly identifies missing features."""

    async def test_detects_missing_ball_on_post(
        self, llm_client, cat_scratcher_screenshots
    ):
        """Test that evaluation fails when ball is missing from post."""
        # Build requirements that include a ball
        requirements = build_requirements_summary(
            original_request="A cat scratcher with a plate and a post",
            modification_requests=[
                "Add a ball to the top of the post",
                "The ball needs to be bigger than the post",
            ],
        )

        # Current code (no ball)
        code = """result = (
    cq.Workplane("XY")
    .rect(300, 200)
    .extrude(20)
    .faces(">Z")
    .workplane()
    .circle(30)
    .extrude(150)
)"""

        prompt = build_evaluation_prompt(
            requirements_summary=requirements,
            current_code=code,
        )

        message = LLMMessage(
            role="user",
            content=prompt,
            images=list(cat_scratcher_screenshots.values()),
        )

        response = await llm_client.generate(EVALUATION_SYSTEM_PROMPT, [message])

        # Parse the response
        result = parse_evaluation_response(response.content)

        # Should FAIL because ball is missing
        assert result["passed"] is False, (
            f"Evaluation should FAIL when ball is missing. "
            f"Got: {result['summary']}\nRaw: {response.content[:500]}"
        )

        # Should mention the missing ball in summary or issues
        response_lower = response.content.lower()
        assert "ball" in response_lower or "sphere" in response_lower, (
            f"Response should mention missing ball/sphere. Got: {response.content[:500]}"
        )

    async def test_passes_when_all_features_present(
        self, llm_client, good_cat_scratcher_screenshots
    ):
        """Test that evaluation passes when all features are present."""
        # Build requirements
        requirements = build_requirements_summary(
            original_request="A cat scratcher with a plate and a post",
            modification_requests=[
                "Add a ball to the top of the post",
                "The ball needs to be bigger than the post",
            ],
        )

        # Code with ball
        code = """result = (
    cq.Workplane("XY")
    .box(40, 40, 5)
    .edges(">Z")
    .fillet(2)
    .faces(">Z")
    .workplane()
    .circle(10)
    .extrude(100)
    .faces(">Z")
    .workplane()
    .sphere(12)
)"""

        prompt = build_evaluation_prompt(
            requirements_summary=requirements,
            current_code=code,
        )

        message = LLMMessage(
            role="user",
            content=prompt,
            images=list(good_cat_scratcher_screenshots.values()),
        )

        response = await llm_client.generate(EVALUATION_SYSTEM_PROMPT, [message])

        # Parse the response
        result = parse_evaluation_response(response.content)

        # Should PASS because all features are present
        assert result["passed"] is True, (
            f"Evaluation should PASS when all features present. "
            f"Got: {result['summary']}\nRaw: {response.content[:500]}"
        )


class TestEvaluationResponseFormat:
    """Test that the LLM follows the expected response format."""

    async def test_response_contains_checking_requirements_section(
        self, llm_client, cat_scratcher_screenshots
    ):
        """Test that response includes CHECKING REQUIREMENTS section."""
        requirements = build_requirements_summary(
            original_request="A plate with a post",
            modification_requests=["Add a ball on top"],
        )

        prompt = build_evaluation_prompt(
            requirements_summary=requirements,
            current_code="result = cq.Workplane().box(10,10,10)",
        )

        message = LLMMessage(
            role="user",
            content=prompt,
            images=list(cat_scratcher_screenshots.values()),
        )

        response = await llm_client.generate(EVALUATION_SYSTEM_PROMPT, [message])

        # Should have the CHECKING REQUIREMENTS section
        assert "CHECKING REQUIREMENTS" in response.content.upper() or "REQUIREMENT" in response.content.upper(), (
            f"Response should have requirements checking section. Got: {response.content[:500]}"
        )

    async def test_response_contains_verdict(
        self, llm_client, cat_scratcher_screenshots
    ):
        """Test that response includes a VERDICT."""
        requirements = build_requirements_summary(
            original_request="A simple box",
            modification_requests=[],
        )

        prompt = build_evaluation_prompt(
            requirements_summary=requirements,
            current_code="result = cq.Workplane().box(10,10,10)",
        )

        message = LLMMessage(
            role="user",
            content=prompt,
            images=list(cat_scratcher_screenshots.values()),
        )

        response = await llm_client.generate(EVALUATION_SYSTEM_PROMPT, [message])

        # Should have VERDICT or PASS/FAIL
        response_upper = response.content.upper()
        has_verdict = "VERDICT" in response_upper or "PASS" in response_upper or "FAIL" in response_upper
        assert has_verdict, (
            f"Response should contain VERDICT or PASS/FAIL. Got: {response.content[:500]}"
        )


class TestEvaluationEdgeCases:
    """Test edge cases in evaluation."""

    async def test_single_requirement_evaluation(self, llm_client, cat_scratcher_screenshots):
        """Test evaluation with only original request, no modifications."""
        requirements = build_requirements_summary(
            original_request="A rectangular plate with a cylindrical post on top",
            modification_requests=[],
        )

        prompt = build_evaluation_prompt(
            requirements_summary=requirements,
            current_code="result = cq.Workplane().box(300,200,20)",
        )

        message = LLMMessage(
            role="user",
            content=prompt,
            images=list(cat_scratcher_screenshots.values()),
        )

        response = await llm_client.generate(EVALUATION_SYSTEM_PROMPT, [message])
        result = parse_evaluation_response(response.content)

        # The iteration 10 screenshots show a plate with a post, so this should pass
        # (or at least recognize the basic shape)
        assert "raw" in result  # Basic sanity check that parsing worked
