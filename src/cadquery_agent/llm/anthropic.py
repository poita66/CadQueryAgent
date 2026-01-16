"""Anthropic Claude client implementation."""

import os
from typing import Any

from cadquery_agent.llm.client import BaseLLMClient, LLMMessage, LLMResponse


class AnthropicClient(BaseLLMClient):
    """LLM client for Anthropic's Claude models and compatible APIs."""

    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        api_key: str | None = None,
        base_url: str | None = None,
        max_tokens: int = 4096,
    ) -> None:
        api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError(
                "Anthropic API key required. Set ANTHROPIC_API_KEY environment variable "
                "or pass api_key parameter."
            )
        super().__init__(model=model, api_key=api_key)
        self.base_url = base_url or os.environ.get("ANTHROPIC_BASE_URL")
        self.max_tokens = max_tokens
        self._client: Any = None

    def _get_client(self) -> Any:
        """Lazy-load the Anthropic client."""
        if self._client is None:
            try:
                import anthropic
            except ImportError:
                raise ImportError("anthropic package required. Install with: pip install anthropic")
            self._client = anthropic.Anthropic(
                api_key=self.api_key,
                base_url=self.base_url,
            )
        return self._client

    async def generate(
        self,
        system_prompt: str,
        messages: list[LLMMessage],
    ) -> LLMResponse:
        """
        Generate a response using Claude.

        Args:
            system_prompt: System instructions
            messages: Conversation messages with optional images

        Returns:
            LLMResponse with generated code
        """
        client = self._get_client()

        # Build messages in Anthropic format
        anthropic_messages: list[dict[str, Any]] = []

        for msg in messages:
            content: list[dict[str, Any]] = []

            # Add images first (if any)
            if msg.images:
                for image_bytes in msg.images:
                    content.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": self.encode_image(image_bytes),
                            },
                        }
                    )

            # Add text content
            if msg.content:
                content.append(
                    {
                        "type": "text",
                        "text": msg.content,
                    }
                )

            anthropic_messages.append(
                {
                    "role": msg.role,
                    "content": content,
                }
            )

        # Call API (sync for now, can be made async with httpx)
        response = client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system_prompt,
            messages=anthropic_messages,
        )

        # Extract content
        content_text = ""
        for block in response.content:
            if block.type == "text":
                content_text += block.text

        return LLMResponse(
            content=content_text,
            model=response.model,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
            raw_response=response,
        )
