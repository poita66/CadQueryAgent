# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build and Development Commands

```bash
# Install with all LLM providers
uv pip install -e ".[all]"

# Run the TUI application
uv run cadquery-agent

# Lint
uv run ruff check src/
uv run ruff format src/

# Type check
uv run mypy src/

# Run tests
uv run pytest                                        # all tests
uv run pytest tests/test_prompts.py -v               # unit tests only
uv run pytest tests/test_code_generation.py -v       # LLM integration tests
uv run pytest tests/test_specific.py -k "test_name"  # single test
```

## Testing

Tests are in `tests/` and use pytest with pytest-asyncio.

### Test Categories

**Unit tests (no LLM required):**
- `test_prompts.py` - Prompt building and response parsing (29 tests)
- `test_executor.py` - CadQuery code execution and validation (16 tests)

**Integration tests (require LLM API key):**
- `test_evaluation_integration.py` - Evaluation with rendered images (5 tests)
- `test_code_generation.py` - Code generation from prompts (17 tests)

### Running Integration Tests

Integration tests require `OPENAI_API_KEY` set. They use devstral-small via Mistral API by default:

```bash
export OPENAI_API_KEY=your_key_here
uv run pytest tests/test_code_generation.py -v
```

### Stochastic Test Handling

LLM responses are non-deterministic. Tests that may fail intermittently use the `@llm_stochastic` decorator:

```python
from .conftest import llm_stochastic

@llm_stochastic(runs=3, min_success_rate=0.66)
async def test_complex_generation(self, llm_client):
    # Runs 3 times, passes if 2/3 succeed
    ...
```

This decorator:
- Runs the test `n` times (default: 3)
- Passes if at least `min_success_rate` of runs succeed (default: 66%)
- Reports all failure details if threshold not met

### Test Fixtures

Shared fixtures in `tests/conftest.py`:
- `llm_client` - Configured LLM client for devstral-small
- `project_screenshots_dir` - Path to test project screenshots
- `load_screenshots(dir, iteration)` - Load screenshots for testing

## Architecture

CadQuery Agent is a TUI application that uses LLMs to iteratively generate CadQuery CAD models. The key architectural principle is **stateless LLM context**: each LLM request is self-contained with original request, current code, and screenshots—no conversation history is passed to prevent context degradation.

### Core Flow

1. User enters design request → LLM generates CadQuery code
2. Code executes in sandboxed subprocess → PyVista renders 4-view screenshots
3. User requests modifications → LLM receives: original request + current code + screenshots + modification
4. Auto-evaluation checks if requirements are met → auto-fix if failed

### Key Components

All source code is in `src/cadquery_agent/`.

**`app.py`** - Main Textual app, orchestrates the iteration loop:
- `_handle_modification()` - Entry point for user requests
- `_generate_initial()` / `_generate_iteration()` - LLM code generation
- `_execute_and_render()` - Sandboxed execution + PyVista rendering
- `_run_evaluation()` - LLM-based design evaluation against requirements

**`llm/client.py`** - Provider-agnostic LLM interface:
- `LLMClient` protocol with `generate(system_prompt, messages)`
- Implementations: `anthropic.py`, `openai.py`, `ollama.py`
- Factory: `create_llm_client(provider, model, api_key, base_url)`

**`cadquery/executor.py`** - Sandboxed code execution:
- Runs in subprocess with timeout and memory limits
- AST validation blocks dangerous imports/builtins
- Only allows: cadquery, math, numpy
- Code must assign to `result` variable (Workplane or Assembly)
- Timeout handling allows user to continue waiting or cancel

**`renderer/pyvista.py`** - Multi-view screenshot rendering:
- Uses OCC direct tessellation (not STL) for clean edges
- Orthographic projection with topological edge extraction
- Renders front, right, top, isometric views

**`models.py`** - Core data models:
- `Project` - contains original request and list of `Iteration`s
- `Iteration` - code, modification request, screenshots, error
- Supports viewing/navigating iteration history and rollback

**`llm/prompts.py`** - All LLM prompt templates:
- `SYSTEM_PROMPT` - CadQuery expert instructions
- `build_iteration_prompt()` - Stateless context assembly
- `EVALUATION_SYSTEM_PROMPT` - Design review prompts

**`storage/`** - Project and history persistence:
- `project.py` - Save/load projects as JSON with screenshots
- `history.py` - Command history for the input prompt

### TUI Structure

- `tui/screens/main.py` - Main screen with code panel, screenshots, input
- `tui/screens/project_list.py` - Project browser for loading saved projects
- `tui/widgets/` - CodePanel, ScreenshotGrid, InputPrompt, ProgressDialog, TimeoutDialog
- Uses Textual's async workers for background LLM/render operations
- Command palette (Ctrl+P) provides searchable access to all commands

### Configuration

Settings loaded from `~/.config/cadquery-agent/config.toml` or environment variables with `CADQUERY_AGENT_` prefix. Key config sections: `llm`, `renderer`, `executor`, `evaluation`.

## LLM Provider Setup

```bash
# Anthropic
export ANTHROPIC_API_KEY=...

# OpenAI or compatible (Z.AI, etc.)
export OPENAI_API_KEY=...
# Set base_url in config.toml for compatible providers
```
