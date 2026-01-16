"""LLM client protocol and factory."""

import base64
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass
class LLMMessage:
    """A message to send to the LLM."""

    role: str  # "user" or "assistant"
    content: str
    images: list[bytes] | None = None  # None = no images (not even empty array)


@dataclass
class LLMResponse:
    """Response from the LLM."""

    content: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)
    raw_response: Any = None


@runtime_checkable
class LLMClient(Protocol):
    """Protocol for LLM clients."""

    async def generate(
        self,
        system_prompt: str,
        messages: list[LLMMessage],
    ) -> LLMResponse:
        """
        Generate a response from the LLM.

        Args:
            system_prompt: System instructions for the model
            messages: List of messages in the conversation

        Returns:
            LLMResponse with generated content
        """
        ...


class BaseLLMClient(ABC):
    """Base class for LLM client implementations."""

    def __init__(self, model: str, api_key: str | None = None) -> None:
        self.model = model
        self.api_key = api_key

    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        messages: list[LLMMessage],
    ) -> LLMResponse:
        """Generate a response from the LLM."""
        pass

    @staticmethod
    def encode_image(image_bytes: bytes) -> str:
        """Encode image bytes to base64 string."""
        return base64.standard_b64encode(image_bytes).decode("utf-8")


def create_llm_client(
    provider: str,
    model: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> LLMClient:
    """
    Factory function to create an LLM client.

    Args:
        provider: The LLM provider ("anthropic", "openai", "ollama")
        model: The model name/ID
        api_key: Optional API key (uses environment variable if not provided)
        base_url: Optional base URL for API (for compatible providers like Z.AI)

    Returns:
        An LLM client instance

    Raises:
        ValueError: If the provider is not supported
    """
    provider = provider.lower()

    if provider == "anthropic":
        from cadquery_agent.llm.anthropic import AnthropicClient

        return AnthropicClient(model=model, api_key=api_key, base_url=base_url)
    elif provider == "openai":
        from cadquery_agent.llm.openai import OpenAIClient

        return OpenAIClient(model=model, api_key=api_key, base_url=base_url)
    elif provider == "ollama":
        from cadquery_agent.llm.ollama import OllamaClient

        return OllamaClient(model=model, base_url=base_url or "http://localhost:11434")
    else:
        raise ValueError(f"Unsupported LLM provider: {provider}")
