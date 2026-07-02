"""Factory for creating embedding provider instances."""
from __future__ import annotations

from typing import Any, Dict, List, Type

from .base import BaseEmbeddingProvider


class EmbeddingFactory:
    """Factory for creating and managing embedding providers.

    Supports built-in providers (openai, local) and allows
    registering custom providers at runtime.
    """

    _providers: Dict[str, Type[BaseEmbeddingProvider]] = {}

    @classmethod
    def _ensure_builtins(cls) -> None:
        """Lazily register built-in providers to avoid circular imports."""
        if cls._providers:
            return
        from .openai_embeddings import OpenAIEmbeddingProvider
        from .local_embeddings import LocalEmbeddingProvider

        cls._providers["openai"] = OpenAIEmbeddingProvider
        cls._providers["local"] = LocalEmbeddingProvider

    @classmethod
    def create(
        cls, provider_name: str, config: Dict[str, Any]
    ) -> BaseEmbeddingProvider:
        """Create an embedding provider instance by name.

        Args:
            provider_name: Registered provider name (e.g. 'openai', 'local').
            config: Provider-specific configuration dict.

        Returns:
            An initialized BaseEmbeddingProvider subclass instance.

        Raises:
            ValueError: If provider_name is not registered.
        """
        cls._ensure_builtins()
        provider_cls = cls._providers.get(provider_name.lower())
        if provider_cls is None:
            available = ", ".join(sorted(cls._providers.keys()))
            raise ValueError(
                f"Unknown embedding provider '{provider_name}'. "
                f"Available providers: {available}"
            )
        return provider_cls(config)

    @classmethod
    def register(
        cls, name: str, provider_cls: Type[BaseEmbeddingProvider]
    ) -> None:
        """Register a custom embedding provider class.

        Args:
            name: Unique name for this provider type.
            provider_cls: A BaseEmbeddingProvider subclass.
        """
        cls._ensure_builtins()
        cls._providers[name.lower()] = provider_cls

    @classmethod
    def available(cls) -> List[str]:
        """Return a sorted list of registered provider names."""
        cls._ensure_builtins()
        return sorted(cls._providers.keys())
