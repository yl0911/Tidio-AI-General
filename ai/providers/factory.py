"""Factory for creating LLM provider instances."""
from __future__ import annotations

from typing import Any, Dict, List, Type

from .base import BaseLLMProvider


class ProviderFactory:
    """Factory for creating and managing LLM providers.

    Supports built-in providers (openai, openai_compatible, anthropic, gemini)
    and allows registering custom providers at runtime.
    """

    _providers: Dict[str, Type[BaseLLMProvider]] = {}

    @classmethod
    def _ensure_builtins(cls) -> None:
        """Lazily register built-in providers to avoid circular imports."""
        if cls._providers:
            return
        from .openai_provider import OpenAIProvider
        from .openai_compatible import OpenAICompatibleProvider
        from .anthropic_provider import AnthropicProvider
        from .gemini_provider import GeminiProvider

        cls._providers["openai"] = OpenAIProvider
        cls._providers["openai_compatible"] = OpenAICompatibleProvider
        cls._providers["anthropic"] = AnthropicProvider
        cls._providers["gemini"] = GeminiProvider

    @classmethod
    def create(
        cls, provider_name: str, config: Dict[str, Any]
    ) -> BaseLLMProvider:
        """Create a provider instance by name.

        Args:
            provider_name: Registered provider name (e.g. 'openai').
            config: Provider-specific configuration dict.

        Returns:
            An initialized BaseLLMProvider subclass instance.

        Raises:
            ValueError: If provider_name is not registered.
        """
        cls._ensure_builtins()
        provider_cls = cls._providers.get(provider_name.lower())
        if provider_cls is None:
            available = ", ".join(sorted(cls._providers.keys()))
            raise ValueError(
                f"Unknown provider '{provider_name}'. "
                f"Available providers: {available}"
            )
        return provider_cls(config)

    @classmethod
    def register(
        cls, name: str, provider_cls: Type[BaseLLMProvider]
    ) -> None:
        """Register a custom provider class.

        Args:
            name: Unique name for this provider type.
            provider_cls: A BaseLLMProvider subclass.
        """
        cls._ensure_builtins()
        cls._providers[name.lower()] = provider_cls

    @classmethod
    def available(cls) -> List[str]:
        """Return a sorted list of registered provider names."""
        cls._ensure_builtins()
        return sorted(cls._providers.keys())
