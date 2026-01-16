# CadQuery Agent

LLM-powered CLI agent for iterative CadQuery CAD design.

## Features

- **Stateless LLM Context**: Each iteration sends only essential context (original request, current code, screenshots) to prevent context poisoning
- **Provider Agnostic**: Supports Anthropic, OpenAI, Ollama, and OpenAI-compatible APIs (Z.AI, etc.)
- **Multi-View Rendering**: Front, right, top, and isometric views via PyVista
- **Sandboxed Execution**: CadQuery code runs in subprocess with restricted imports
- **Project Persistence**: Save/load projects with full iteration history

## Installation

```bash
pip install -e ".[all]"
```

## Usage

```bash
# Set your API key
export OPENAI_API_KEY=your-key

# Run with default settings
cadquery-agent

# Or configure for a different provider
cadquery-agent config --provider openai --model gpt-4o
```

## Configuration

Create `~/.config/cadquery-agent/config.toml`:

```toml
[llm]
provider = "openai"
model = "glm-4.6v"
base_url = "https://api.z.ai/api/coding/paas/v4"
```

## Commands

- `/help` - Show help
- `/new` - Start new project
- `/save` - Save project
- `/load <id>` - Load project
- `/list` - List projects
- `/export` - Export model
