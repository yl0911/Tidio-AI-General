"""OpenAI embedding provider using aiohttp."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

import aiohttp

from .base import BaseEmbeddingProvider, EmbeddingResponse


class OpenAIEmbeddingProvider(BaseEmbeddingProvider):
    """OpenAI embeddings API provider.

    Supports text-embedding-3-small, text-embedding-3-large,
    text-embedding-ada-002, and any other OpenAI embedding model.
    """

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
            timeout = aiohttp.ClientTimeout(total=60)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    async def _request_embeddings(
        self, texts: List[str]
    ) -> tuple[List[List[float]], Dict[str, int]]:
        """Send embedding request and return (embeddings_list, usage)."""
        session = await self._get_session()

        payload: Dict[str, Any] = {
            "model": self.model,
            "input": texts,
        }

        if self.dimensions:
            payload["dimensions"] = self.dimensions

        url = f"{self.base_url}/embeddings"

        async with session.post(url, json=payload) as resp:
            if resp.status != 200:
                body = await resp.text()
                raise Exception(
                    f"OpenAI Embeddings API error {resp.status}: {body}"
                )

            data = await resp.json()

        # Extract embeddings in input order
        embeddings_data = sorted(
            data.get("data", []), key=lambda x: x.get("index", 0)
        )
        embeddings = [item.get("embedding", []) for item in embeddings_data]

        usage = data.get("usage", {})
        return embeddings, {
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
        }

    async def embed(self, text: str) -> EmbeddingResponse:
        """Generate embedding for a single text."""
        embeddings, usage = await self._request_embeddings([text])
        embedding_vector = embeddings[0] if embeddings else []

        return EmbeddingResponse(
            embedding=embedding_vector,
            model=self.model,
            provider="openai",
            dimensions=len(embedding_vector),
            usage=usage,
        )

    async def embed_batch(self, texts: List[str]) -> List[EmbeddingResponse]:
        """Generate embeddings for multiple texts in one API call."""
        if not texts:
            return []

        embeddings, usage = await self._request_embeddings(texts)

        return [
            EmbeddingResponse(
                embedding=emb,
                model=self.model,
                provider="openai",
                dimensions=len(emb),
                usage=usage,
            )
            for emb in embeddings
        ]

    async def close(self) -> None:
        """Close the aiohttp session."""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None
