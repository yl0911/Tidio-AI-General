"""Abstract base class for embedding providers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class EmbeddingResponse:
    """Unified embedding response."""
    embedding: List[float]
    model: str
    provider: str
    dimensions: int = 0
    usage: Dict[str, int] = field(default_factory=dict)


class BaseEmbeddingProvider(ABC):
    """Abstract base class for embedding providers."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.model = config.get("model", "")
        self.dimensions = config.get("dimensions", 512)

    @abstractmethod
    async def embed(self, text: str) -> EmbeddingResponse:
        """Generate embedding for text."""
        ...

    @abstractmethod
    async def embed_batch(self, texts: List[str]) -> List[EmbeddingResponse]:
        """Generate embeddings for multiple texts."""
        ...

    @abstractmethod
    async def close(self) -> None:
        """Clean up resources."""
        ...
