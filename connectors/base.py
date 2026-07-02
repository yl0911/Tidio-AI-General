"""Abstract base classes for platform connectors."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncIterator, Callable, Dict, List, Optional


class MessageRole(Enum):
    VISITOR = "visitor"
    OPERATOR = "operator"
    BOT = "bot"
    SYSTEM = "system"


@dataclass
class BaseMessage:
    """Unified message format across all platforms."""
    message_id: str
    visitor_id: str
    conversation_id: str
    text: str
    role: MessageRole
    timestamp: float = field(default_factory=time.time)
    operator_id: Optional[str] = None
    operator_name: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)  # Platform-native data


@dataclass
class BaseSession:
    """Session/conversation state, platform-agnostic."""
    session_id: str
    visitor_id: str
    visitor_name: str = "Anonymous"
    visitor_email: str = "unknown"
    messages: List[BaseMessage] = field(default_factory=list)
    is_active: bool = True
    created_at: float = field(default_factory=time.time)
    last_message_at: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class VisitorInfo:
    """Unified visitor profile from any platform."""
    visitor_id: str
    name: str = "Anonymous"
    email: str = "unknown"
    country: str = "unknown"
    city: str = "unknown"
    platform_data: Dict[str, Any] = field(default_factory=dict)


class BaseConnector(ABC):
    """Abstract base class for messaging platform connectors.

    All connectors must implement these methods to integrate with
    the AI orchestrator. The connector handles platform-specific
    transport and translates to/from the unified BaseMessage format.
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self._connected = False

    @abstractmethod
    async def connect(self) -> None:
        """Establish connection to the platform."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Gracefully disconnect."""
        ...

    @abstractmethod
    async def send_message(self, visitor_id: str, text: str,
                           conversation_id: Optional[str] = None,
                           metadata: Optional[Dict[str, Any]] = None) -> bool:
        """Send a message to a visitor."""
        ...

    @abstractmethod
    async def receive_messages(self) -> AsyncIterator[BaseMessage]:
        """Async generator yielding incoming messages."""
        ...

    @abstractmethod
    async def fetch_conversation(self, visitor_id: str,
                                  limit: int = 100) -> Optional[BaseSession]:
        """Fetch conversation history for a visitor."""
        ...

    @abstractmethod
    async def fetch_visitor_info(self, visitor_id: str) -> Optional[VisitorInfo]:
        """Fetch visitor profile from the platform."""
        ...

    @abstractmethod
    async def send_typing_indicator(self, visitor_id: str,
                                     is_typing: bool = True) -> None:
        """Send or stop typing indicator."""
        ...

    def is_connected(self) -> bool:
        """Check if connector is currently connected."""
        return self._connected

    # --- Optional methods with default implementations ---

    async def on_startup(self) -> None:
        """Called once after connect() succeeds."""
        pass

    async def on_shutdown(self) -> None:
        """Called before disconnect()."""
        pass

    async def transfer_to_human(self, visitor_id: str,
                                 reason: str = "") -> bool:
        """Transfer conversation to human operator (if supported)."""
        return False

    async def sync_tags(self, visitor_id: str,
                        tags: List[Dict[str, Any]]) -> bool:
        """Sync classification tags to visitor profile (if supported)."""
        return False

    async def fetch_messages(self, visitor_id: str,
                              limit: int = 100) -> List[Dict[str, Any]]:
        """Fetch raw messages for correlation pipeline compatibility."""
        session = await self.fetch_conversation(visitor_id, limit)
        if session:
            return [{"text": m.text, "type": m.role.value, "timestamp": m.timestamp,
                     "operator_id": m.operator_id, "raw": m.raw} for m in session.messages]
        return []


class BaseEventHandler(ABC):
    """Abstract event handler for connector events."""

    @abstractmethod
    async def on_message(self, message: BaseMessage) -> None:
        ...

    @abstractmethod
    async def on_session_start(self, session: BaseSession) -> None:
        ...

    @abstractmethod
    async def on_session_end(self, session: BaseSession) -> None:
        ...

    @abstractmethod
    async def on_operator_join(self, visitor_id: str, operator_name: str) -> None:
        ...

    @abstractmethod
    async def on_error(self, error: Exception, context: Dict[str, Any]) -> None:
        ...
