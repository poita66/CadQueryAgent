"""Ollama client implementation for local models."""

from typing import Any

import httpx

from cadquery_agent.llm.client import BaseLLMClient, LLMMessage, LLMResponse


class OllamaClient(BaseLLMClient):
    """LLM client for Ollama local models."""

    def __init__(
        self,
        model: str = "llama3.2-vision",
        base_url: str = "http://localhost:11434",
    ) -> None:
        super().__init__(model=model, api_key=None)
        self.base_url = base_url.rstrip("/")

    async def generate(
        self,
        system_prompt: str,
        messages: list[LLMMessage],
    ) -> LLMResponse:
        """
        Generate a response using Ollama.

        Args:
            system_prompt: System instructions
            messages: Conversation messages with optional images

        Returns:
            LLMResponse with generated code
        """
        # Build messages in Ollama format
        ollama_messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt}
        ]

        for msg in messages:
            message_dict: dict[str, Any] = {
                "role": msg.role,
                "content": msg.content,
            }

            # Add images if present
            if msg.images:
                message_dict["images"] = [
                    self.encode_image(img) for img in msg.images
                ]

            ollama_messages.append(message_dict)

        # Call Ollama API
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": ollama_messages,
                    "stream": False,
                },
            )
            response.raise_for_status()
            data = response.json()

        content_text = data.get("message", {}).get("content", "")

        return LLMResponse(
            content=content_text,
            model=self.model,
            usage={
                "input_tokens": data.get("prompt_eval_count", 0),
                "output_tokens": data.get("eval_count", 0),
            },
            raw_response=data,
        )
