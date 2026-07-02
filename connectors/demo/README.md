# Creating a Custom Connector

This guide walks you through creating a custom connector for the Tidio-AI-General platform. Connectors abstract messaging platform specifics so the AI orchestrator can work uniformly across Tidio, Intercom, Zendesk, custom platforms, and more.

## Overview

A connector is a Python package under `connectors/` that implements the `BaseConnector` abstract class. Each connector lives in its own subdirectory:

```
connectors/
    __init__.py
    base.py
    registry.py
    events.py
    your_platform/          <-- your connector here
        __init__.py
        connector.py
        adapter.py          (optional) message format adapter
```

## Step 1: Create the Package Structure

Create a new directory under `connectors/` for your platform:

```bash
mkdir connectors/myplatform
touch connectors/myplatform/__init__.py
touch connectors/myplatform/connector.py
```

## Step 2: Implement the Connector Class

Create `connectors/myplatform/connector.py`:

```python
"""MyPlatform connector implementation."""
from __future__ import annotations

from typing import Any, AsyncIterator, Dict, List, Optional

from ..base import (
    BaseConnector,
    BaseMessage,
    BaseSession,
    MessageRole,
    VisitorInfo,
)


class MyPlatformConnector(BaseConnector):
    """Connector for MyPlatform messaging service."""

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        # Store platform-specific config
        self.api_key = config.get("api_key", "")
        self.endpoint = config.get("endpoint", "")

    async def connect(self) -> None:
        """Establish connection to MyPlatform."""
        # Initialize your WebSocket/REST clients here
        self._connected = True

    async def disconnect(self) -> None:
        """Gracefully disconnect from MyPlatform."""
        # Close connections, clean up resources
        self._connected = False

    async def send_message(
        self,
        visitor_id: str,
        text: str,
        conversation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Send a message through MyPlatform's API."""
        # Call your platform's send API
        # Return True on success, False on failure
        return True

    async def receive_messages(self) -> AsyncIterator[BaseMessage]:
        """Yield incoming messages as they arrive."""
        # Typically backed by a WebSocket listener or polling loop
        # Convert platform-native messages to BaseMessage
        async for native_msg in self._listen():
            yield self._convert_message(native_msg)

    async def fetch_conversation(
        self, visitor_id: str, limit: int = 100
    ) -> Optional[BaseSession]:
        """Fetch conversation history from MyPlatform."""
        # Call your platform's conversation history API
        # Convert to BaseSession
        return BaseSession(
            session_id=f"session_{visitor_id}",
            visitor_id=visitor_id,
        )

    async def fetch_visitor_info(self, visitor_id: str) -> Optional[VisitorInfo]:
        """Fetch visitor profile from MyPlatform."""
        # Call your platform's visitor/profile API
        return VisitorInfo(
            visitor_id=visitor_id,
            name="Visitor",
        )

    async def send_typing_indicator(
        self, visitor_id: str, is_typing: bool = True
    ) -> None:
        """Send typing indicator through MyPlatform."""
        # Most platforms have a typing indicator API
        pass
```

## Step 3: Implement Required Methods

You **must** implement these abstract methods:

| Method | Purpose |
|--------|---------|
| `connect()` | Establish connection (WebSocket, REST client, etc.) |
| `disconnect()` | Clean up and close connections |
| `send_message()` | Send a message to a visitor |
| `receive_messages()` | Async generator yielding `BaseMessage` objects |
| `fetch_conversation()` | Retrieve conversation history as `BaseSession` |
| `fetch_visitor_info()` | Retrieve visitor profile as `VisitorInfo` |
| `send_typing_indicator()` | Show/hide typing indicator |

### Optional Methods (override as needed)

| Method | Purpose | Default |
|--------|---------|---------|
| `on_startup()` | Hook called after `connect()` succeeds | No-op |
| `on_shutdown()` | Hook called before `disconnect()` | No-op |
| `transfer_to_human()` | Transfer conversation to human agent | Returns `False` |
| `sync_tags()` | Sync classification tags to visitor | Returns `False` |
| `fetch_messages()` | Fetch raw messages for correlation pipeline | Converts from `fetch_conversation()` |

## Step 4: Export the Connector

In `connectors/myplatform/__init__.py`:

```python
from .connector import MyPlatformConnector
```

## Step 5: Register the Connector

The connector is automatically discovered by `ConnectorRegistry.discover()` which scans subdirectories for `connector.py` files containing `BaseConnector` subclasses.

You can also register manually:

```python
from connectors import ConnectorRegistry
from connectors.myplatform import MyPlatformConnector

registry = ConnectorRegistry()
registry.register("myplatform", MyPlatformConnector)

# Create an instance
connector = registry.create("myplatform", {
    "api_key": "your-api-key",
    "endpoint": "https://api.myplatform.com",
})
```

## Step 6: (Optional) Create a Message Adapter

If your platform uses a complex native message format, create `connectors/myplatform/adapter.py`:

```python
"""MyPlatform message format adapter."""
from ..base import BaseMessage, MessageRole


def native_to_base(native_msg: dict, visitor_id: str = "") -> BaseMessage:
    """Convert a MyPlatform native message to BaseMessage."""
    return BaseMessage(
        message_id=native_msg["id"],
        visitor_id=visitor_id or native_msg.get("sender_id", ""),
        conversation_id=native_msg.get("conversation_id", ""),
        text=native_msg.get("body", ""),
        role=MessageRole.VISITOR if native_msg.get("type") == "incoming" else MessageRole.OPERATOR,
        timestamp=native_msg.get("created_at", 0),
        raw=native_msg,
    )


def base_to_native(base_msg: BaseMessage) -> dict:
    """Convert BaseMessage to MyPlatform native format."""
    return {
        "body": base_msg.text,
        "sender_id": base_msg.visitor_id,
        "conversation_id": base_msg.conversation_id,
    }
```

## Step 7: Test Your Connector

Use the `DemoConnector` as a reference for testing patterns:

```python
import asyncio
from connectors.myplatform import MyPlatformConnector

async def test():
    connector = MyPlatformConnector({"api_key": "test-key"})
    await connector.connect()

    # Test sending
    result = await connector.send_message("visitor_1", "Hello!")
    print(f"Send result: {result}")

    # Test fetching conversation
    session = await connector.fetch_conversation("visitor_1")
    print(f"Session: {session}")

    # Test fetching visitor info
    info = await connector.fetch_visitor_info("visitor_1")
    print(f"Visitor: {info}")

    await connector.disconnect()

asyncio.run(test())
```

## Best Practices

1. **Always convert to BaseMessage**: Never expose platform-native types outside your connector.
2. **Handle errors gracefully**: Wrap API calls in try/except and return sensible defaults.
3. **Use the `raw` field**: Store the original platform message in `BaseMessage.raw` for debugging.
4. **Support reconnection**: Implement `on_startup()` / `on_shutdown()` for clean lifecycle management.
5. **Log operations**: Use consistent logging with your connector name prefix.
6. **Thread safety**: If using background tasks (WebSocket listeners), use `asyncio.Lock` for shared state.
