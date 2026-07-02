"""Tidio message format adapter.

Translates Tidio-specific message formats to/from the unified BaseMessage format.
This module serves as the translation layer between Tidio's native API message
structures and the platform-agnostic BaseMessage used throughout the orchestrator.

Tidio messages from the REST API typically have this structure:
    {
        "id": "msg_abc123",
        "content": "Hello!",
        "type": "message",           # "message", "system", "quick_reply", etc.
        "author": {
            "id": "visitor_xyz",
            "type": "visitor",       # "visitor", "operator", "bot"
            "name": "John"
        },
        "timestamp": 1700000000000,  # Millisecond epoch
        "metadata": { ... }
    }
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from ..base import BaseMessage, MessageRole


# Mapping from Tidio author type strings to MessageRole enum values
_TIDIO_ROLE_MAP = {
    "visitor": MessageRole.VISITOR,
    "operator": MessageRole.OPERATOR,
    "bot": MessageRole.BOT,
    "system": MessageRole.SYSTEM,
}

# Reverse mapping from MessageRole to Tidio author type strings
_ROLE_TO_TIDIO_MAP = {
    MessageRole.VISITOR: "visitor",
    MessageRole.OPERATOR: "operator",
    MessageRole.BOT: "bot",
    MessageRole.SYSTEM: "system",
}


def tidio_message_to_base(tidio_msg: dict, visitor_id: str = "") -> BaseMessage:
    """Convert a Tidio API message dict to BaseMessage.

    Translates Tidio's native message structure into the unified
    BaseMessage format. Handles both REST API responses and
    WebSocket message payloads.

    Args:
        tidio_msg: A dictionary representing a Tidio API message.
            Expected keys: id, content/text, type, author, timestamp.
        visitor_id: Fallback visitor ID if not present in the message.
            Useful when the message comes from a context where the
            visitor ID is already known (e.g., from a stream ID).

    Returns:
        A BaseMessage instance with the converted data.
        The original Tidio message is preserved in the `raw` field.
    """
    # Extract message ID
    message_id = str(tidio_msg.get("id", tidio_msg.get("message_id", "")))

    # Extract text content (Tidio uses "content" in REST API, "text" in WebSocket)
    text = tidio_msg.get("content", tidio_msg.get("text", tidio_msg.get("body", "")))

    # Extract author information
    author = tidio_msg.get("author", {})
    author_type = author.get("type", tidio_msg.get("type", "visitor"))

    # Determine the role
    role = _TIDIO_ROLE_MAP.get(author_type, MessageRole.VISITOR)

    # Determine visitor_id: prefer explicit param, fallback to author
    resolved_visitor_id = visitor_id
    if not resolved_visitor_id and role == MessageRole.VISITOR:
        resolved_visitor_id = author.get("id", "")
    elif not resolved_visitor_id:
        resolved_visitor_id = tidio_msg.get("visitor_id", "")

    # Extract operator info
    operator_id = None
    operator_name = None
    if role in (MessageRole.OPERATOR, MessageRole.BOT):
        operator_id = author.get("id")
        operator_name = author.get("name")

    # Convert timestamp (Tidio uses milliseconds, BaseMessage uses seconds)
    raw_timestamp = tidio_msg.get("timestamp", tidio_msg.get("created_at", 0))
    if raw_timestamp > 1e12:  # Likely milliseconds
        timestamp = raw_timestamp / 1000.0
    elif raw_timestamp > 0:
        timestamp = float(raw_timestamp)
    else:
        timestamp = time.time()

    # Conversation/stream ID
    conversation_id = tidio_msg.get(
        "conversation_id",
        tidio_msg.get("stream_id", f"conv_{resolved_visitor_id}")
    )

    # Build metadata from Tidio-specific fields
    metadata = tidio_msg.get("metadata", {})
    msg_type = tidio_msg.get("type", "")
    if msg_type:
        metadata["tidio_type"] = msg_type

    return BaseMessage(
        message_id=message_id,
        visitor_id=resolved_visitor_id,
        conversation_id=conversation_id,
        text=text,
        role=role,
        timestamp=timestamp,
        operator_id=operator_id,
        operator_name=operator_name,
        metadata=metadata,
        raw=tidio_msg,  # Preserve original for debugging
    )


def base_message_to_tidio(base_msg: BaseMessage) -> dict:
    """Convert BaseMessage to Tidio API message format.

    Translates the unified BaseMessage back into Tidio's native
    format for sending through the Tidio API.

    Args:
        base_msg: A BaseMessage instance to convert.

    Returns:
        A dictionary in Tidio API message format, suitable for
        sending via TidioAPIClient or WebSocketOperations.
    """
    # Determine author type
    author_type = _ROLE_TO_TIDIO_MAP.get(base_msg.role, "bot")

    # Build the Tidio message dict
    tidio_msg: Dict[str, Any] = {
        "content": base_msg.text,
        "type": "message",
        "author": {
            "type": author_type,
        },
    }

    # Include message ID if present
    if base_msg.message_id:
        tidio_msg["id"] = base_msg.message_id

    # Include operator info for non-visitor messages
    if base_msg.operator_id:
        tidio_msg["author"]["id"] = base_msg.operator_id
    if base_msg.operator_name:
        tidio_msg["author"]["name"] = base_msg.operator_name

    # Include visitor_id
    if base_msg.visitor_id:
        tidio_msg["visitor_id"] = base_msg.visitor_id

    # Include conversation ID
    if base_msg.conversation_id:
        tidio_msg["conversation_id"] = base_msg.conversation_id

    # Convert timestamp back to milliseconds for Tidio
    if base_msg.timestamp:
        tidio_msg["timestamp"] = int(base_msg.timestamp * 1000)

    # Merge metadata
    if base_msg.metadata:
        tidio_msg["metadata"] = base_msg.metadata

    return tidio_msg
