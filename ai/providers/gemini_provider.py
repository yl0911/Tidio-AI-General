"""Google Gemini LLM provider using aiohttp REST API."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional

import aiohttp

from .base import BaseLLMProvider, LLMMessage, LLMResponse


class GeminiProvider(BaseLLMProvider):
    """Google Gemini API provider via REST (generativelanguage API)."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.api_key: str = config.get("api_key", "")
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create the aiohttp session."""
        if self._session is None or self._session.closed:
            headers = {"Content-Type": "application/json"}
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    @staticmethod
    def _translate_messages(
        messages: List[LLMMessage],
    ) -> tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
        """Translate LLMMessage list to Gemini format.

        Returns:
            (system_instruction, contents)
            System messages become systemInstruction.
            User/assistant messages map to "user"/"model" roles.
        """
        system_parts: List[str] = []
        contents: List[Dict[str, Any]] = []

        for msg in messages:
            if msg.role == "system":
                system_parts.append(msg.content)
            else:
                # Gemini uses "user" and "model" instead of "assistant"
                gemini_role = "model" if msg.role == "assistant" else "user"
                contents.append({
                    "role": gemini_role,
                    "parts": [{"text": msg.content}],
                })

        system_instruction = None
        if system_parts:
            system_instruction = {
                "parts": [{"text": "\n\n".join(system_parts)}]
            }

        return system_instruction, contents

    async def chat_completion(
        self,
        messages: List[LLMMessage],
        response_format: Optional[Dict[str, Any]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> LLMResponse:
        """Send a generateContent request to Gemini."""
        session = await self._get_session()
        system_instruction, contents = self._translate_messages(messages)

        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
            },
        }

        if system_instruction:
            payload["systemInstruction"] = system_instruction

        if max_tokens is not None:
            payload["generationConfig"]["maxOutputTokens"] = max_tokens

        if response_format is not None:
            # Gemini supports response_mime_type for JSON output
            if response_format.get("type") == "json_object":
                payload["generationConfig"]["responseMimeType"] = "application/json"
            elif "json_schema" in response_format:
                payload["generationConfig"]["responseMimeType"] = "application/json"
                payload["generationConfig"]["responseSchema"] = response_format[
                    "json_schema"
                ].get("schema", response_format["json_schema"])

        # Merge extra kwargs
        for key, value in kwargs.items():
            if key not in payload:
                payload[key] = value

        url = (
            f"{self.BASE_URL}/models/{self.model}:generateContent"
            f"?key={self.api_key}"
        )
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            start_time = time.monotonic()
            try:
                async with session.post(url, json=payload) as resp:
                    elapsed_ms = (time.monotonic() - start_time) * 1000

                    if resp.status == 429 or resp.status >= 500:
                        body = await resp.text()
                        last_error = Exception(
                            f"Gemini API error {resp.status}: {body}"
                        )
                        if attempt < self.max_retries:
                            wait = min(2 ** attempt, 30)
                            await asyncio.sleep(wait)
                            continue
                        raise last_error

                    if resp.status != 200:
                        body = await resp.text()
                        raise Exception(
                            f"Gemini API error {resp.status}: {body}"
                        )

                    data = await resp.json()

                    # Parse Gemini response
                    candidates = data.get("candidates", [])
                    text = ""
                    finish_reason = None

                    if candidates:
                        candidate = candidates[0]
                        content = candidate.get("content", {})
                        parts = content.get("parts", [])
                        text = "".join(
                            part.get("text", "") for part in parts
                        )
                        finish_reason = candidate.get("finishReason")

                    # Usage metadata
                    usage_meta = data.get("usageMetadata", {})

                    return LLMResponse(
                        text=text,
                        model=self.model,
                        provider="gemini",
                        usage={
                            "prompt_tokens": usage_meta.get(
                                "promptTokenCount", 0
                            ),
                            "completion_tokens": usage_meta.get(
                                "candidatesTokenCount", 0
                            ),
                            "total_tokens": usage_meta.get(
                                "totalTokenCount", 0
                            ),
                        },
                        latency_ms=elapsed_ms,
                        raw_response=data,
                        finish_reason=finish_reason,
                    )

            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last_error = e
                if attempt < self.max_retries:
                    wait = min(2 ** attempt, 30)
                    await asyncio.sleep(wait)
                    continue
                raise

        raise last_error or Exception("Gemini request failed after retries")

    async def close(self) -> None:
        """Close the aiohttp session."""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    async def health_check(self) -> bool:
        """Check if the Gemini API is reachable."""
        try:
            session = await self._get_session()
            url = f"{self.BASE_URL}/models?key={self.api_key}"
            async with session.get(url) as resp:
                return resp.status == 200
        except Exception:
            return False
