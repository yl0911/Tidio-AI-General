"""OpenAI LLM provider using aiohttp."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional

import aiohttp

from .base import BaseLLMProvider, LLMMessage, LLMResponse


class OpenAIProvider(BaseLLMProvider):
    """OpenAI API provider using aiohttp for async HTTP calls."""

    BASE_URL = "https://api.openai.com/v1"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.api_key: str = config.get("api_key", "")
        self.base_url: str = config.get("base_url", self.BASE_URL).rstrip("/")
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create the aiohttp session."""
        if self._session is None or self._session.closed:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    async def chat_completion(
        self,
        messages: List[LLMMessage],
        response_format: Optional[Dict[str, Any]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> LLMResponse:
        """Send a chat completion request to OpenAI."""
        session = await self._get_session()

        # Build request payload
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": m.role, "content": m.content}
                for m in messages
            ],
            "temperature": temperature,
        }

        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        if response_format is not None:
            payload["response_format"] = response_format

        # Merge any extra kwargs (e.g. top_p, frequency_penalty)
        for key, value in kwargs.items():
            if key not in payload:
                payload[key] = value

        url = f"{self.base_url}/chat/completions"
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            start_time = time.monotonic()
            try:
                async with session.post(url, json=payload) as resp:
                    elapsed_ms = (time.monotonic() - start_time) * 1000

                    if resp.status == 429 or resp.status >= 500:
                        # Retryable error
                        body = await resp.text()
                        last_error = Exception(
                            f"OpenAI API error {resp.status}: {body}"
                        )
                        if attempt < self.max_retries:
                            wait = min(2 ** attempt, 30)
                            await asyncio.sleep(wait)
                            continue
                        raise last_error

                    if resp.status != 200:
                        body = await resp.text()
                        raise Exception(
                            f"OpenAI API error {resp.status}: {body}"
                        )

                    data = await resp.json()

                    # Parse response
                    choice = data.get("choices", [{}])[0]
                    message = choice.get("message", {})
                    usage = data.get("usage", {})

                    return LLMResponse(
                        text=message.get("content", ""),
                        model=data.get("model", self.model),
                        provider="openai",
                        usage={
                            "prompt_tokens": usage.get("prompt_tokens", 0),
                            "completion_tokens": usage.get("completion_tokens", 0),
                            "total_tokens": usage.get("total_tokens", 0),
                        },
                        latency_ms=elapsed_ms,
                        raw_response=data,
                        finish_reason=choice.get("finish_reason"),
                    )

            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last_error = e
                elapsed_ms = (time.monotonic() - start_time) * 1000
                if attempt < self.max_retries:
                    wait = min(2 ** attempt, 30)
                    await asyncio.sleep(wait)
                    continue
                raise

        # Should not reach here, but just in case
        raise last_error or Exception("OpenAI request failed after retries")

    async def close(self) -> None:
        """Close the aiohttp session."""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    async def health_check(self) -> bool:
        """Check if the OpenAI API is reachable."""
        try:
            session = await self._get_session()
            url = f"{self.base_url}/models"
            async with session.get(url) as resp:
                return resp.status == 200
        except Exception:
            return False
