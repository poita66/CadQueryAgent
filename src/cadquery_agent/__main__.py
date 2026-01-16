"""CLI entry point for CadQuery Agent."""

import sys
from pathlib import Path

import click

from cadquery_agent import __version__


@click.group(invoke_without_command=True)
@click.version_option(version=__version__, prog_name="cadquery-agent")
@click.pass_context
def main(ctx: click.Context) -> None:
    """CadQuery Agent - LLM-powered iterative CAD design.

    An interactive TUI for creating CadQuery models through natural language
    with visual feedback and iterative refinement.
    """
    if ctx.invoked_subcommand is None:
        # Default: launch TUI with new project
        _run_tui()


@main.command()
def new() -> None:
    """Start a new design project."""
    _run_tui()


@main.command()
@click.argument("project_id")
def open(project_id: str) -> None:
    """Open an existing project by ID."""
    from cadquery_agent.config import get_settings
    from cadquery_agent.storage.project import ProjectStorage

    settings = get_settings()
    storage = ProjectStorage(settings.storage.projects_dir)

    try:
        project = storage.load(project_id)
        _run_tui(project=project)
    except FileNotFoundError:
        click.echo(f"Project not found: {project_id}", err=True)
        sys.exit(1)


@main.command(name="list")
def list_projects() -> None:
    """List all saved projects."""
    from cadquery_agent.config import get_settings
    from cadquery_agent.storage.project import ProjectStorage

    settings = get_settings()
    storage = ProjectStorage(settings.storage.projects_dir)

    projects = storage.list_projects()

    if not projects:
        click.echo("No saved projects.")
        return

    click.echo("Saved projects:\n")
    for p in projects:
        request_preview = p["original_request"][:60]
        if len(p["original_request"]) > 60:
            request_preview += "..."
        click.echo(f"  {p['id']}  [{p['iteration_count']} iterations]")
        click.echo(f"    {request_preview}")
        click.echo(f"    Updated: {p['updated_at']}")
        click.echo()


@main.command()
@click.option(
    "--provider",
    type=click.Choice(["anthropic", "openai", "ollama"]),
    help="LLM provider to use",
)
@click.option("--model", help="Model name/ID")
@click.option("--show", is_flag=True, help="Show current configuration")
def config(provider: str | None, model: str | None, show: bool) -> None:
    """Configure the agent settings."""
    from cadquery_agent.config import get_config_path, get_settings

    settings = get_settings()

    if show or (not provider and not model):
        click.echo("Current configuration:\n")
        click.echo(f"  LLM Provider: {settings.llm.provider}")
        click.echo(f"  Model: {settings.llm.model}")
        click.echo(f"  API Key Env: {settings.llm.api_key_env}")
        click.echo(f"\n  Config file: {get_config_path()}")
        return

    # Update config
    config_path = get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    # Build TOML content
    toml_content = "[llm]\n"
    if provider:
        toml_content += f'provider = "{provider}"\n'
        # Set default model for provider
        if not model:
            if provider == "anthropic":
                model = "claude-sonnet-4-20250514"
            elif provider == "openai":
                model = "gpt-4o"
            elif provider == "ollama":
                model = "llama3.2-vision"

    if model:
        toml_content += f'model = "{model}"\n'

    # Set appropriate API key env
    if provider == "anthropic":
        toml_content += 'api_key_env = "ANTHROPIC_API_KEY"\n'
    elif provider == "openai":
        toml_content += 'api_key_env = "OPENAI_API_KEY"\n'

    config_path.write_text(toml_content)
    click.echo(f"Configuration saved to: {config_path}")


@main.command()
@click.argument("project_id")
@click.option(
    "--format",
    "export_format",
    type=click.Choice(["step", "stl", "py"]),
    default="step",
    help="Export format",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Output file path",
)
def export(project_id: str, export_format: str, output: str | None) -> None:
    """Export a project's model to a file."""
    from cadquery_agent.cadquery.executor import CadQueryExecutor
    from cadquery_agent.config import get_settings
    from cadquery_agent.storage.project import ProjectStorage

    settings = get_settings()
    storage = ProjectStorage(settings.storage.projects_dir)

    try:
        project = storage.load(project_id)
    except FileNotFoundError:
        click.echo(f"Project not found: {project_id}", err=True)
        sys.exit(1)

    if not project.current_code:
        click.echo("Project has no code to export.", err=True)
        sys.exit(1)

    # Execute to get result
    executor = CadQueryExecutor()
    result = executor.execute(project.current_code)

    if not result.success:
        click.echo(f"Code execution failed: {result.error}", err=True)
        sys.exit(1)

    # Determine output path
    if output:
        output_path = Path(output)
    else:
        output_path = Path.cwd() / f"{project_id}.{export_format}"

    # Export
    import cadquery as cq

    try:
        # Handle Assembly by converting to compound
        export_obj = result.result
        if hasattr(export_obj, "toCompound"):
            # Assembly - convert to compound for export
            export_obj = export_obj.toCompound()

        if export_format == "step":
            cq.exporters.export(export_obj, str(output_path), exportType="STEP")
        elif export_format == "stl":
            cq.exporters.export(export_obj, str(output_path), exportType="STL")
        elif export_format == "py":
            output_path.write_text(project.current_code)

        click.echo(f"Exported to: {output_path}")
    except Exception as e:
        click.echo(f"Export failed: {e}", err=True)
        sys.exit(1)


@main.command()
@click.argument("project_id")
@click.confirmation_option(prompt="Are you sure you want to delete this project?")
def delete(project_id: str) -> None:
    """Delete a saved project."""
    from cadquery_agent.config import get_settings
    from cadquery_agent.storage.project import ProjectStorage

    settings = get_settings()
    storage = ProjectStorage(settings.storage.projects_dir)

    try:
        storage.load(project_id)  # Verify it exists
        storage.delete(project_id)
        click.echo(f"Deleted project: {project_id}")
    except FileNotFoundError:
        click.echo(f"Project not found: {project_id}", err=True)
        sys.exit(1)


def _run_tui(project: "Project | None" = None) -> None:
    """Run the TUI application."""
    from cadquery_agent.app import run_app
    from cadquery_agent.config import get_settings

    settings = get_settings()
    run_app(settings=settings, project=project)


if __name__ == "__main__":
    main()
