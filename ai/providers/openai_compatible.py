"""OpenAI-compatible provider for DeepSeek, Ollama, OpenRouter, etc."""
from __future__ import annotations

from typing import Any, Dict

from .openai_provider import OpenAIProvider


class OpenAICompatibleProvider(OpenAIProvider):
    """Provider for any OpenAI-compatible API.

    Works with DeepSeek, Ollama, OpenRouter, Together AI, Groq,
    and any other service that implements the OpenAI chat completions
    interface. The only difference from OpenAIProvider is that the
    base_url is read from config (required) rather than defaulting
    to the OpenAI endpoint.
    """

    def __init__(self, config: Dict[str, Any]):
        # Ensure base_url is set from config before calling super().__init__
        # If not provided, fall back to the standard OpenAI URL
        if "base_url" not in config or not config["base_url"]:
            config = dict(config)
            config["base_url"] = self.BASE_URL
        super().__init__(config)

    async def chat_completion(self, messages, response_format=None,
                              temperature=0.7, max_tokens=None, **kwargs):
        """Delegate to parent, overriding provider name in the response."""
        response = await super().chat_completion(
            messages=messages,
            response_format=response_format,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
        # Mark as openai_compatible so callers know the actual backend
        response.provider = "openai_compatible"
        return response
