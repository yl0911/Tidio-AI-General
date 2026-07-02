"""Demo connector for testing and development.

A simple in-memory connector that simulates a messaging platform.
Use this to test the orchestrator pipeline without connecting to
a real platform. Supports simulating incoming messages via the
simulate_incoming() method.

Usage:
    connector = DemoConnector({"name": "demo"})
    await connector.connect()

    # Simulate an incoming message
    await connector.simulate_incoming("Hello!", "visitor_123")

    # Receive messages
    async for msg in connector.receive_messages():
        print(msg.text)

    # Send a reply
    await connector.send_message("visitor_123", "Hi there!")
"""
from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional

from ..base import (
    BaseConnector,
    BaseMessage,
    BaseSession,
    MessageRole,
    VisitorInfo,
)


class DemoConnector(BaseConnector):
    """Demo connector that simulates a messaging platform in-memory.

    All operations are logged to stdout. Incoming messages can be
    injected via simulate_incoming(). Outgoing messages are printed
    and optionally echoed back into the receive queue.

    Config options:
        name: Display name for this connector instance (default: "demo").
        echo_back: Whether sent messages are echoed back as BOT messages (default: True).
    """

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.name = config.get("name", "demo")
        self.echo_back = config.get("echo_back", True)
        self._queue: asyncio.Queue[BaseMessage] = asyncio.Queue()
        self._sessions: Dict[str, BaseSession] = {}
        self._message_log: List[BaseMessage] = []

    async def connect(self) -> None:
        """Establish connection (marks connector as connected)."""
        print(f"[DemoConnector:{self.name}] Connecting...")
        self._connected = True
        print(f"[DemoConnector:{self.name}] Connected successfully.")

    async def disconnect(self) -> None:
        """Gracefully disconnect."""
        print(f"[DemoConnector:{self.name}] Disconnecting...")
        self._connected = False
        # Put a sentinel None to unblock any waiting receive_messages()
        await self._queue.put(None)  # type: ignore[arg-type]
        print(f"[DemoConnector:{self.name}] Disconnected.")

    async def send_message(
        self,
        visitor_id: str,
        text: str,
        conversation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Send a message to a visitor.

        Prints the message and optionally echoes it back into the
        receive queue as a BOT message.

        Args:
            visitor_id: Target visitor identifier.
            text: Message text to send.
            conversation_id: Optional conversation identifier.
            metadata: Optional metadata dict.

        Returns:
            True on success.
        """
        print(f"[DemoConnector:{self.name}] SEND to {visitor_id}: {text}")

        msg = BaseMessage(
            message_id=str(uuid.uuid4()),
            visitor_id=visitor_id,
            conversation_id=conversation_id or f"conv_{visitor_id}",
            text=text,
            role=MessageRole.BOT,
            timestamp=time.time(),
            metadata=metadata or {},
        )
        self._message_log.append(msg)

        # Ensure a session exists
        if visitor_id not in self._sessions:
            self._sessions[visitor_id] = BaseSession(
                session_id=f"session_{visitor_id}",
                visitor_id=visitor_id,
            )
        self._sessions[visitor_id].messages.append(msg)
        self._sessions[visitor_id].last_message_at = msg.timestamp

        if self.echo_back:
            await self._queue.put(msg)

        return True

    async def receive_messages(self) -> AsyncIterator[BaseMessage]:
        """Async generator yielding incoming messages from the queue.

        Yields messages until disconnect() is called (which puts
        a None sentinel into the queue).
        """
        print(f"[DemoConnector:{self.name}] Listening for incoming messages...")
        while True:
            msg = await self._queue.get()
            if msg is None:
                # Sentinel: connector disconnected
                break
            print(f"[DemoConnector:{self.name}] RECEIVED from {msg.visitor_id}: {msg.text}")
            self._message_log.append(msg)

            # Ensure a session exists
            if msg.visitor_id not in self._sessions:
                self._sessions[msg.visitor_id] = BaseSession(
                    session_id=f"session_{msg.visitor_id}",
                    visitor_id=msg.visitor_id,
                )
            self._sessions[msg.visitor_id].messages.append(msg)
            self._sessions[msg.visitor_id].last_message_at = msg.timestamp

            yield msg

    async def fetch_conversation(
        self, visitor_id: str, limit: int = 100
    ) -> Optional[BaseSession]:
        """Fetch conversation history for a visitor.

        Returns a stored session if one exists, otherwise creates
        and returns a dummy session.

        Args:
            visitor_id: The visitor to fetch conversation for.
            limit: Maximum number of messages to include.

        Returns:
            A BaseSession with conversation history, or None.
        """
        print(f"[DemoConnector:{self.name}] Fetching conversation for {visitor_id} (limit={limit})")

        if visitor_id in self._sessions:
            session = self._sessions[visitor_id]
            # Apply limit
            if limit and len(session.messages) > limit:
                session.messages = session.messages[-limit:]
            return session

        # Return a dummy session
        dummy = BaseSession(
            session_id=f"session_{visitor_id}",
            visitor_id=visitor_id,
            visitor_name="Demo Visitor",
            visitor_email="demo@example.com",
            is_active=True,
        )
        self._sessions[visitor_id] = dummy
        return dummy

    async def fetch_visitor_info(self, visitor_id: str) -> Optional[VisitorInfo]:
        """Fetch visitor profile from the platform.

        Returns a dummy visitor profile.

        Args:
            visitor_id: The visitor to fetch info for.

        Returns:
            A VisitorInfo with demo data.
        """
        print(f"[DemoConnector:{self.name}] Fetching visitor info for {visitor_id}")
        return VisitorInfo(
            visitor_id=visitor_id,
            name="Demo Visitor",
            email="demo@example.com",
            country="US",
            city="San Francisco",
            platform_data={"source": "demo", "demo": True},
        )

    async def send_typing_indicator(
        self, visitor_id: str, is_typing: bool = True
    ) -> None:
        """Send or stop typing indicator.

        Args:
            visitor_id: The visitor to send typing indicator to.
            is_typing: True to start typing, False to stop.
        """
        state = "typing" if is_typing else "stopped typing"
        print(f"[DemoConnector:{self.name}] {state} for {visitor_id}")

    async def simulate_incoming(
        self,
        text: str,
        visitor_id: str = "demo_visitor",
        conversation_id: Optional[str] = None,
        role: MessageRole = MessageRole.VISITOR,
    ) -> BaseMessage:
        """Inject a simulated incoming message into the receive queue.

        This is the primary testing entry point. The message will be
        yielded by the next iteration of receive_messages().

        Args:
            text: The message text.
            visitor_id: The simulated visitor identifier.
            conversation_id: Optional conversation identifier.
            role: Message role (default: VISITOR).

        Returns:
            The created BaseMessage instance.
        """
        msg = BaseMessage(
            message_id=str(uuid.uuid4()),
            visitor_id=visitor_id,
            conversation_id=conversation_id or f"conv_{visitor_id}",
            text=text,
            role=role,
            timestamp=time.time(),
        )
        print(f"[DemoConnector:{self.name}] SIMULATE incoming from {visitor_id}: {text}")
        await self._queue.put(msg)
        return msg

    def get_message_log(self) -> List[BaseMessage]:
        """Return the full message log for inspection."""
        return list(self._message_log)

    def clear_message_log(self) -> None:
        """Clear the message log."""
        self._message_log.clear()
