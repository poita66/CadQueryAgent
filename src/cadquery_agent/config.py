"""Configuration management for CadQuery Agent."""

import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMConfig(BaseModel):
    """LLM provider configuration."""

    provider: str = Field(default="anthropic", description="LLM provider name")
    model: str = Field(default="claude-sonnet-4-20250514", description="Model name/ID")
    api_key_env: str = Field(
        default="ANTHROPIC_API_KEY",
        description="Environment variable name for API key",
    )
    base_url: str | None = Field(
        default=None,
        description="Base URL for API (for compatible providers like Z.AI)",
    )
    max_tokens: int = Field(default=4096, description="Maximum tokens in response")


class RendererConfig(BaseModel):
    """Renderer configuration."""

    resolution_width: int = Field(default=800, description="Image width in pixels")
    resolution_height: int = Field(default=600, description="Image height in pixels")
    background_color: str = Field(default="white", description="Background color")
    model_color: str = Field(default="#4a90d9", description="Model color")
    edge_color: str = Field(default="black", description="Edge color")
    show_edges: bool = Field(default=True, description="Show edges on model")

    @property
    def resolution(self) -> tuple[int, int]:
        """Get resolution as tuple."""
        return (self.resolution_width, self.resolution_height)


class ExecutorConfig(BaseModel):
    """CadQuery executor configuration."""

    timeout_seconds: float = Field(default=30.0, description="Execution timeout")
    memory_limit_mb: int = Field(default=512, description="Memory limit in MB")


class StorageConfig(BaseModel):
    """Project storage configuration."""

    projects_dir: Path = Field(
        default_factory=lambda: Path.home() / ".cadquery-agent" / "projects",
        description="Directory for project storage",
    )
    screenshots_dir: Path = Field(
        default_factory=lambda: Path.home() / ".cadquery-agent" / "screenshots",
        description="Directory for screenshots",
    )


class EvaluationConfig(BaseModel):
    """Evaluation configuration."""

    auto_evaluate: bool = Field(
        default=True,
        description="Automatically evaluate after each generation",
    )
    auto_fix_on_fail: bool = Field(
        default=True,
        description="Automatically attempt to fix issues when evaluation fails",
    )
    max_fix_attempts: int = Field(
        default=2,
        description="Maximum number of fix attempts after evaluation failure",
    )


class Settings(BaseSettings):
    """Application settings loaded from environment and config file."""

    model_config = SettingsConfigDict(
        env_prefix="CADQUERY_AGENT_",
        env_nested_delimiter="__",
        toml_file="config.toml",
    )

    llm: LLMConfig = Field(default_factory=LLMConfig)
    renderer: RendererConfig = Field(default_factory=RendererConfig)
    executor: ExecutorConfig = Field(default_factory=ExecutorConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)

    @classmethod
    def load(cls, config_path: Path | None = None) -> "Settings":
        """
        Load settings from config file and environment.

        Priority (highest to lowest):
        1. Environment variables
        2. Config file
        3. Default values
        """
        if config_path and config_path.exists():
            import tomllib

            with open(config_path, "rb") as f:
                config_data = tomllib.load(f)
            return cls(**config_data)
        return cls()


def get_config_path() -> Path:
    """Get the default config file path."""
    # Check XDG config first
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        return Path(xdg_config) / "cadquery-agent" / "config.toml"

    # Fall back to ~/.config
    return Path.home() / ".config" / "cadquery-agent" / "config.toml"


def get_default_settings() -> Settings:
    """Get settings, loading from default config path if it exists."""
    config_path = get_config_path()
    return Settings.load(config_path if config_path.exists() else None)


# Global settings instance (lazy loaded)
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get the global settings instance."""
    global _settings
    if _settings is None:
        _settings = get_default_settings()
    return _settings


def configure(
    provider: str | None = None,
    model: str | None = None,
    **kwargs: Any,
) -> Settings:
    """
    Update settings programmatically.

    Args:
        provider: LLM provider name
        model: Model name/ID
        **kwargs: Additional settings to update

    Returns:
        Updated settings instance
    """
    global _settings
    settings = get_settings()

    if provider:
        settings.llm.provider = provider
    if model:
        settings.llm.model = model

    _settings = settings
    return settings
