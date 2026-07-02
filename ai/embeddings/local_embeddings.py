"""Local embedding provider using sentence-transformers."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from .base import BaseEmbeddingProvider, EmbeddingResponse


class LocalEmbeddingProvider(BaseEmbeddingProvider):
    """Local embedding provider using sentence-transformers.

    Requires the sentence-transformers package:
        pip install sentence-transformers

    Supports any model available through the Hugging Face Hub,
    such as all-MiniLM-L6-v2, all-mpnet-base-v2, etc.
    """

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        # Support both "model_name" (config.yaml convention) and "model" (fallback)
        self.model_name: str = config.get(
            "model_name", config.get("model", "all-MiniLM-L6-v2")
        )
        self.device: str = config.get("device", "cpu")
        self.normalize_embeddings: bool = config.get(
            "normalize_embeddings", False
        )
        self._model: Optional[Any] = None
        self._loaded = False

    def _ensure_loaded(self) -> None:
        """Lazily load the sentence-transformers model."""
        if self._loaded:
            return

        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            raise ImportError(
                "sentence-transformers is required for LocalEmbeddingProvider. "
                "Install it with:  pip install sentence-transformers"
            )

        self._model = SentenceTransformer(
            self.model_name, device=self.device
        )
        self._loaded = True

    async def embed(self, text: str) -> EmbeddingResponse:
        """Generate embedding for a single text."""
        self._ensure_loaded()

        # Run encoding in a thread to avoid blocking the event loop
        loop = asyncio.get_event_loop()
        embedding = await loop.run_in_executor(
            None,
            lambda: self._model.encode(
                text,
                normalize_embeddings=self.normalize_embeddings,
                convert_to_numpy=True,
            ),
        )

        embedding_list = embedding.tolist()

        return EmbeddingResponse(
            embedding=embedding_list,
            model=self.model_name,
            provider="local",
            dimensions=len(embedding_list),
        )

    async def embed_batch(self, texts: List[str]) -> List[EmbeddingResponse]:
        """Generate embeddings for multiple texts in a single batch."""
        if not texts:
            return []

        self._ensure_loaded()

        loop = asyncio.get_event_loop()
        embeddings = await loop.run_in_executor(
            None,
            lambda: self._model.encode(
                texts,
                normalize_embeddings=self.normalize_embeddings,
                convert_to_numpy=True,
                show_progress_bar=False,
            ),
        )

        results = []
        for emb in embeddings:
            emb_list = emb.tolist()
            results.append(
                EmbeddingResponse(
                    embedding=emb_list,
                    model=self.model_name,
                    provider="local",
                    dimensions=len(emb_list),
                )
            )

        return results

    async def close(self) -> None:
        """Free the model from memory."""
        if self._model is not None:
            # Remove reference to allow garbage collection
            del self._model
            self._model = None
            self._loaded = False

            # Try to free GPU memory if CUDA is available
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except ImportError:
                pass
