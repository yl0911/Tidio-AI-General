"""AI Client - Multi-provider wrapper with retry logic."""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from .providers.base import BaseLLMProvider, LLMMessage, LLMResponse
from .providers.factory import ProviderFactory
from .embeddings.base import BaseEmbeddingProvider, EmbeddingResponse
from .embeddings.factory import EmbeddingFactory


class AIClient:
    """Multi-provider AI client with retry logic.

    Replaces the Bytewall-specific client with a provider-agnostic interface.
    Supports OpenAI, Anthropic, Gemini, and any OpenAI-compatible API.
    """

    def __init__(self, config: Any):
        self.config = config
        self.provider: Optional[BaseLLMProvider] = None
        self.embedding_provider: Optional[BaseEmbeddingProvider] = None
        self._initialized = False

        # Read settings from config
        if hasattr(config, 'ai'):
            self.ai_config = config.ai
        else:
            self.ai_config = config

        # Retry settings
        self.retry_delays = getattr(self.ai_config, 'retry_delays', [5, 10, 30])
        self.max_retries = getattr(self.ai_config, 'max_retries', 3)
        self.max_server_error_retries = getattr(
            self.ai_config, 'max_server_error_retries', 10
        )

    async def initialize(self) -> None:
        """Initialize the configured LLM and embedding providers."""
        if self._initialized:
            return

        # LLM Provider
        if hasattr(self.config, 'llm'):
            llm_config = self.config.llm
            provider_name = (
                llm_config.get('provider', 'openai')
                if isinstance(llm_config, dict)
                else getattr(llm_config, 'provider', 'openai')
            )
            provider_cfg = (
                llm_config.get('config', {})
                if isinstance(llm_config, dict)
                else {
                    'api_key': getattr(llm_config, 'api_key', ''),
                    'model': getattr(llm_config, 'model', ''),
                    'base_url': getattr(llm_config, 'base_url', ''),
                    'timeout_seconds': getattr(
                        llm_config, 'timeout_seconds', 60
                    ),
                    'max_retries': getattr(llm_config, 'max_retries', 3),
                }
            )
        else:
            provider_name = 'openai'
            provider_cfg = {}

        self.provider = ProviderFactory.create(provider_name, provider_cfg)

        # Embedding Provider
        if hasattr(self.config, 'embeddings'):
            emb_config = self.config.embeddings
            emb_provider_name = (
                emb_config.get('provider', 'openai')
                if isinstance(emb_config, dict)
                else getattr(emb_config, 'provider', 'openai')
            )
            emb_cfg = (
                emb_config.get('config', {})
                if isinstance(emb_config, dict)
                else {
                    'api_key': getattr(emb_config, 'api_key', ''),
                    'model': getattr(emb_config, 'model', ''),
                    'dimensions': getattr(emb_config, 'dimensions', 512),
                }
            )
        else:
            emb_provider_name = 'openai'
            emb_cfg = {}

        self.embedding_provider = EmbeddingFactory.create(
            emb_provider_name, emb_cfg
        )
        self._initialized = True

    async def call_chat_completion(
        self,
        messages: List[Dict[str, str]],
        instructions: Optional[str] = None,
        response_format: Optional[Dict[str, Any]] = None,
        visitor_id: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> Optional[str]:
        """Call LLM with retry logic. Returns response text or None.

        Compatible with the original AIClient interface.
        """
        if not self._initialized:
            await self.initialize()

        # Build message list
        llm_messages: List[LLMMessage] = []
        if instructions:
            llm_messages.append(LLMMessage(role="system", content=instructions))
        for m in messages:
            llm_messages.append(
                LLMMessage(role=m.get("role", "user"), content=m.get("content", ""))
            )

        # Retry with exponential backoff
        last_error: Optional[Exception] = None
        total_attempts = self.max_retries + self.max_server_error_retries

        for attempt in range(total_attempts):
            try:
                response = await self.provider.chat_completion(
                    messages=llm_messages,
                    response_format=response_format,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **kwargs
                )
                # Extract JSON if response format was specified
                text = response.text
                if response_format:
                    text = self._extract_json(text)
                return text

            except Exception as e:
                last_error = e
                error_name = type(e).__name__

                # Determine retry delay
                if attempt < len(self.retry_delays):
                    delay = self.retry_delays[attempt]
                else:
                    delay = min(
                        5 * (2 ** (attempt - len(self.retry_delays))), 60
                    )

                # Log retry (use print since we may not have the logger)
                print(
                    f"[AI] Error ({error_name}): {e}. "
                    f"Retry {attempt + 1} in {delay}s"
                )
                await asyncio.sleep(delay)

        print(f"[AI] All retries exhausted. Last error: {last_error}")
        return None

    async def get_embedding(self, text: str) -> Optional[List[float]]:
        """Generate embedding via configured provider."""
        if not self._initialized:
            await self.initialize()
        if self.embedding_provider:
            try:
                result = await self.embedding_provider.embed(text)
                return result.embedding
            except Exception as e:
                print(f"[AI] Embedding error: {e}")
                return None
        return None

    async def get_embeddings_batch(
        self, texts: List[str]
    ) -> List[Optional[List[float]]]:
        """Generate embeddings for multiple texts."""
        if not self._initialized:
            await self.initialize()
        if self.embedding_provider:
            try:
                results = await self.embedding_provider.embed_batch(texts)
                return [r.embedding for r in results]
            except Exception as e:
                print(f"[AI] Batch embedding error: {e}")
                return [None] * len(texts)
        return [None] * len(texts)

    async def close(self) -> None:
        """Clean up providers."""
        if self.provider:
            await self.provider.close()
        if self.embedding_provider:
            await self.embedding_provider.close()

    @staticmethod
    def _extract_json(text: str) -> str:
        """Extract JSON from AI response (handles markdown code blocks)."""
        if not text:
            return text

        # Try to find JSON in markdown code blocks
        json_match = re.search(
            r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL
        )
        if json_match:
            return json_match.group(1).strip()

        # Try to parse as-is
        text = text.strip()
        if text.startswith('{') or text.startswith('['):
            return text

        return text
