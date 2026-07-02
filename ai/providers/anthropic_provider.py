"""Anthropic Claude LLM provider using aiohttp."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional

import aiohttp

from .base import BaseLLMProvider, LLMMessage, LLMResponse


class AnthropicProvider(BaseLLMProvider):
    """Anthropic Claude API provider."""

    BASE_URL = "https://api.anthropic.com/v1"
    ANTHROPIC_VERSION = "2023-06-01"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.api_key: str = config.get("api_key", "")
        self.anthropic_version: str = config.get(
            "anthropic_version", self.ANTHROPIC_VERSION
        )
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create the aiohttp session."""
        if self._session is None or self._session.closed:
            headers = {
                "x-api-key": self.api_key,
                "anthropic-version": self.anthropic_version,
                "Content-Type": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    @staticmethod
    def _translate_messages(
        messages: List[LLMMessage],
    ) -> tuple[Optional[str], List[Dict[str, str]]]:
        """Translate LLMMessage list to Anthropic format.

        Returns:
            (system_prompt, messages_list)
            System messages are extracted into a separate system parameter.
        """
        system_parts: List[str] = []
        anthropic_messages: List[Dict[str, str]] = []

        for msg in messages:
            if msg.role == "system":
                system_parts.append(msg.content)
            else:
                # Anthropic uses "user" and "assistant" roles (same as OpenAI)
                anthropic_messages.append({
                    "role": msg.role,
                    "content": msg.content,
                })

        system_prompt = "\n\n".join(system_parts) if system_parts else None
        return system_prompt, anthropic_messages

    async def chat_completion(
        self,
        messages: List[LLMMessage],
        response_format: Optional[Dict[str, Any]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> LLMResponse:
        """Send a message creation request to Anthropic."""
        session = await self._get_session()
        system_prompt, anthropic_messages = self._translate_messages(messages)

        # Anthropic requires max_tokens
        effective_max_tokens = max_tokens or 4096

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": anthropic_messages,
            "max_tokens": effective_max_tokens,
            "temperature": temperature,
        }

        if system_prompt:
            payload["system"] = system_prompt

        # Merge extra kwargs
        for key, value in kwargs.items():
            if key not in payload:
                payload[key] = value

        url = f"{self.BASE_URL}/messages"
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            start_time = time.monotonic()
            try:
                async with session.post(url, json=payload) as resp:
                    elapsed_ms = (time.monotonic() - start_time) * 1000

                    if resp.status == 429 or resp.status >= 500:
                        body = await resp.text()
                        last_error = Exception(
                            f"Anthropic API error {resp.status}: {body}"
                        )
                        if attempt < self.max_retries:
                            wait = min(2 ** attempt, 30)
                            await asyncio.sleep(wait)
                            continue
                        raise last_error

                    if resp.status != 200:
                        body = await resp.text()
                        raise Exception(
                            f"Anthropic API error {resp.status}: {body}"
                        )

                    data = await resp.json()

                    # Parse Anthropic response
                    content_blocks = data.get("content", [])
                    text_parts = [
                        block.get("text", "")
                        for block in content_blocks
                        if block.get("type") == "text"
                    ]
                    text = "".join(text_parts)

                    usage_data = data.get("usage", {})
                    stop_reason = data.get("stop_reason")

                    return LLMResponse(
                        text=text,
                        model=data.get("model", self.model),
                        provider="anthropic",
                        usage={
                            "prompt_tokens": usage_data.get("input_tokens", 0),
                            "completion_tokens": usage_data.get("output_tokens", 0),
                            "total_tokens": (
                                usage_data.get("input_tokens", 0)
                                + usage_data.get("output_tokens", 0)
                            ),
                        },
                        latency_ms=elapsed_ms,
                        raw_response=data,
                        finish_reason=stop_reason,
                    )

            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last_error = e
                if attempt < self.max_retries:
                    wait = min(2 ** attempt, 30)
                    await asyncio.sleep(wait)
                    continue
                raise

        raise last_error or Exception("Anthropic request failed after retries")

    async def close(self) -> None:
        """Close the aiohttp session."""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    async def health_check(self) -> bool:
        """Check if the Anthropic API is reachable."""
        try:
            session = await self._get_session()
            # Send a minimal request to verify connectivity and auth
            url = f"{self.BASE_URL}/messages"
            payload = {
                "model": self.model,
                "max_tokens": 1,
                "messages": [{"role": "user", "content": "hi"}],
            }
            async with session.post(url, json=payload) as resp:
                return resp.status in (200, 400)
        except Exception:
            return False
