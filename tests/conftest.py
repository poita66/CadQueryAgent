"""Pytest configuration and shared fixtures for CadQuery Agent tests."""

import functools
import os

import pytest

from cadquery_agent.llm.client import create_llm_client


def llm_stochastic(runs: int = 3, min_success_rate: float = 0.66):
    """
    Decorator for LLM tests that may fail due to non-determinism.

    Runs the test multiple times and passes if at least min_success_rate
    of the runs succeed.

    Args:
        runs: Number of times to run the test
        min_success_rate: Minimum fraction of runs that must pass (0.0 to 1.0)

    Example:
        @llm_stochastic(runs=3, min_success_rate=0.66)
        async def test_generates_valid_code(self, llm_client):
            ...
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            successes = 0
            failures = []

            for i in range(runs):
                try:
                    await func(*args, **kwargs)
                    successes += 1
                except AssertionError as e:
                    failures.append(f"Run {i + 1}: {e}")
                except Exception as e:
                    failures.append(f"Run {i + 1}: {type(e).__name__}: {e}")

            success_rate = successes / runs
            min_successes = int(runs * min_success_rate)

            if successes < min_successes:
                failure_details = "\n".join(failures)
                pytest.fail(
                    f"LLM test failed: {successes}/{runs} runs passed "
                    f"(need {min_successes}, {min_success_rate:.0%} rate)\n"
                    f"Failures:\n{failure_details}"
                )

        return wrapper
    return decorator


@pytest.fixture
def llm_client():
    """Create LLM client configured for devstral-small."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        pytest.skip("OPENAI_API_KEY not set")

    return create_llm_client(
        provider="openai",
        model="devstral-small-latest",
        api_key=api_key,
        base_url="https://api.mistral.ai/v1",
    )


@pytest.fixture
def project_screenshots_dir():
    """Return path to test project screenshots if available."""
    from pathlib import Path

    project_dir = Path.home() / ".cadquery-agent/projects/f3643d49/screenshots"
    if not project_dir.exists():
        pytest.skip("Test project screenshots not available")
    return project_dir


def load_screenshots(screenshot_dir, iteration: int) -> dict[str, bytes]:
    """Load screenshots for a specific iteration."""
    from pathlib import Path

    iter_dir = Path(screenshot_dir) / f"iteration_{iteration:03d}"
    if not iter_dir.exists():
        pytest.skip(f"Iteration {iteration} screenshots not available")

    screenshots = {}
    for view in ["front", "right", "top", "isometric"]:
        path = iter_dir / f"{view}.png"
        if path.exists():
            screenshots[view] = path.read_bytes()

    if len(screenshots) < 4:
        pytest.skip("Not all screenshots available")

    return screenshots
