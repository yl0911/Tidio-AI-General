"""Event types and event data structures for the connector system.

Defines the standard event types emitted by connectors and the
ConnectorEvent dataclass used for event propagation throughout
the orchestrator pipeline.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class EventType(Enum):
    """Types of events emitted by connectors."""

    # Message events
    MESSAGE_RECEIVED = "message_received"
    MESSAGE_SENT = "message_sent"

    # Session lifecycle events
    SESSION_STARTED = "session_started"
    SESSION_ENDED = "session_ended"

    # Operator events
    OPERATOR_JOINED = "operator_joined"
    OPERATOR_LEFT = "operator_left"

    # Typing indicator events
    TYPING_STARTED = "typing_started"
    TYPING_STOPPED = "typing_stopped"

    # Connection events
    CONNECTION_OPENED = "connection_opened"
    CONNECTION_CLOSED = "connection_closed"

    # Error events
    ERROR = "error"


@dataclass
class ConnectorEvent:
    """Represents an event emitted by a connector.

    Events flow from connectors through the event bus to handlers
    registered by the orchestrator, correlation pipeline, and
    other subsystems.

    Attributes:
        event_type: The type of event.
        data: Event-specific payload (message dict, session info, error details, etc.).
        connector_name: Name of the connector that emitted this event.
        timestamp: Unix timestamp when the event was created.
        visitor_id: The visitor associated with this event, if applicable.
    """
    event_type: EventType
    data: Dict[str, Any] = field(default_factory=dict)
    connector_name: str = ""
    timestamp: float = field(default_factory=time.time)
    visitor_id: Optional[str] = None

    def is_message_event(self) -> bool:
        """Check if this is a message-related event."""
        return self.event_type in (EventType.MESSAGE_RECEIVED, EventType.MESSAGE_SENT)

    def is_session_event(self) -> bool:
        """Check if this is a session lifecycle event."""
        return self.event_type in (EventType.SESSION_STARTED, EventType.SESSION_ENDED)

    def is_connection_event(self) -> bool:
        """Check if this is a connection lifecycle event."""
        return self.event_type in (EventType.CONNECTION_OPENED, EventType.CONNECTION_CLOSED)

    def is_error(self) -> bool:
        """Check if this is an error event."""
        return self.event_type == EventType.ERROR

    def __repr__(self) -> str:
        return (
            f"ConnectorEvent(type={self.event_type.value}, "
            f"connector={self.connector_name!r}, "
            f"visitor={self.visitor_id!r})"
        )
