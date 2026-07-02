"""Abstract base class for LLM providers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import time


@dataclass
class LLMMessage:
    """Standard message format for LLM calls."""
    role: str          # "system", "user", "assistant"
    content: str
    name: Optional[str] = None


@dataclass
class LLMResponse:
    """Unified response from any LLM provider."""
    text: str
    model: str
    provider: str
    usage: Dict[str, int] = field(default_factory=dict)
    latency_ms: float = 0.0
    raw_response: Dict[str, Any] = field(default_factory=dict)
    finish_reason: Optional[str] = None


class BaseLLMProvider(ABC):
    """Abstract base class for LLM providers."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.model = config.get("model", "")
        self.timeout = config.get("timeout_seconds", 60)
        self.max_retries = config.get("max_retries", 3)

    @abstractmethod
    async def chat_completion(
        self,
        messages: List[LLMMessage],
        response_format: Optional[Dict[str, Any]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> LLMResponse:
        """Send a chat completion request."""
        ...

    @abstractmethod
    async def close(self) -> None:
        """Clean up provider resources."""
        ...

    async def health_check(self) -> bool:
        """Check if provider is reachable."""
        return True
