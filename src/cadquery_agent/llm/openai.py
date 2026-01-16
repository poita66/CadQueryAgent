"""OpenAI client implementation."""

import os
from typing import Any

from cadquery_agent.llm.client import BaseLLMClient, LLMMessage, LLMResponse


class OpenAIClient(BaseLLMClient):
    """LLM client for OpenAI's GPT models and compatible APIs."""

    def __init__(
        self,
        model: str = "gpt-4o",
        api_key: str | None = None,
        base_url: str | None = None,
        max_tokens: int = 4096,
    ) -> None:
        api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise ValueError(
                "OpenAI API key required. Set OPENAI_API_KEY environment variable "
                "or pass api_key parameter."
            )
        super().__init__(model=model, api_key=api_key)
        self.base_url = base_url or os.environ.get("OPENAI_BASE_URL")
        self.max_tokens = max_tokens
        self._client: Any = None

    def _get_client(self) -> Any:
        """Lazy-load the async OpenAI client."""
        if self._client is None:
            try:
                import openai
            except ImportError:
                raise ImportError("openai package required. Install with: pip install openai")
            self._client = openai.AsyncOpenAI(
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
        Generate a response using GPT-4.

        Args:
            system_prompt: System instructions
            messages: Conversation messages with optional images

        Returns:
            LLMResponse with generated code
        """
        client = self._get_client()

        # Build messages in OpenAI format
        openai_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]

        for msg in messages:
            content: list[dict[str, Any]] = []

            # Add images (if any)
            if msg.images:
                for image_bytes in msg.images:
                    content.append(
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{self.encode_image(image_bytes)}",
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

            # OpenAI accepts string content for simple messages
            if len(content) == 1 and content[0]["type"] == "text":
                openai_messages.append(
                    {
                        "role": msg.role,
                        "content": msg.content,
                    }
                )
            else:
                openai_messages.append(
                    {
                        "role": msg.role,
                        "content": content,
                    }
                )

        # Call API (async)
        response = await client.chat.completions.create(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=openai_messages,
        )

        # Extract content
        content_text = response.choices[0].message.content or ""

        return LLMResponse(
            content=content_text,
            model=response.model,
            usage={
                "input_tokens": response.usage.prompt_tokens if response.usage else 0,
                "output_tokens": response.usage.completion_tokens if response.usage else 0,
            },
            raw_response=response,
        )
