"""Tidio platform connector for Tidio-AI-General.

This connector bridges the unified connector interface with Tidio's
WebSocket and REST API infrastructure. It delegates to the underlying
tidioapi modules (WebSocketClient, WebSocketOperations, TidioAPIClient,
TidioTagSync) for actual platform communication.

Configuration:
    The connector expects a config dict with the following keys:
    {
        "tidio_public_key": "...",       # Tidio public API key
        "tidio_api_key": "...",           # Tidio API token
        "operator_bot_id": "...",         # Bot operator ID
        "operator_joyce_id": "...",       # Joyce (human) operator ID
        "operator_lola_id": "...",        # Lola operator ID (optional)
        "websocket_url": "...",           # WebSocket endpoint (optional, uses default)
        "api_base_url": "...",            # REST API base URL (optional, uses default)
    }
"""
from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Dict, List, Optional

from ..base import (
    BaseConnector,
    BaseMessage,
    BaseSession,
    MessageRole,
    VisitorInfo,
)
from .adapter import tidio_message_to_base, base_message_to_tidio


class TidioConnector(BaseConnector):
    """Connector for the Tidio live chat platform.

    Integrates with Tidio's real-time WebSocket infrastructure for
    sending/receiving messages and the REST API for fetching
    conversation history and visitor profiles.

    Architecture:
        - WebSocket layer: Handles real-time message delivery, typing
          indicators, and operator presence via the CAPAI WebSocket client.
        - REST API layer: Handles conversation history retrieval, visitor
          profile fetching, and tag synchronization via TidioAPIClient.
        - Adapter layer: Converts between Tidio-native message formats
          and the unified BaseMessage format.

    Usage:
        connector = TidioConnector(config)
        await connector.connect()

        async for msg in connector.receive_messages():
            # Process incoming visitor message
            await connector.send_message(msg.visitor_id, "Thanks for reaching out!")

        await connector.disconnect()
    """

    def __init__(self, config: Dict[str, Any]):
        """Initialize the Tidio connector.

        Args:
            config: Configuration dictionary with Tidio API credentials
                and endpoint settings. See module docstring for details.
        """
        super().__init__(config)

        # Tidio-specific settings extracted from config
        self.public_key = config.get("tidio_public_key", "")
        self.api_key = config.get("tidio_api_key", "")
        self.operator_bot_id = config.get("operator_bot_id", "")
        self.operator_joyce_id = config.get("operator_joyce_id", "")
        self.operator_lola_id = config.get("operator_lola_id", "")
        self.websocket_url = config.get("websocket_url", "")
        self.api_base_url = config.get("api_base_url", "")

        # These will be initialized on connect()
        # NOTE: The actual tidioapi modules must be migrated to
        # connectors/tidio/web/ and connectors/tidio/websocket/
        # before these can be fully functional. See MIGRATION_GUIDE.md.
        self._api_client = None
        self._ws_client = None
        self._ws_operations = None
        self._tag_sync = None
        self._message_queue: asyncio.Queue[BaseMessage] = asyncio.Queue()

    async def connect(self) -> None:
        """Establish connection to the Tidio platform.

        Initializes the REST API client and WebSocket client, then
        starts listening for incoming messages. The WebSocket connection
        is used for real-time message delivery, while the REST client
        handles historical data retrieval.

        Note:
            This is currently a stub. To make it fully functional,
            copy the tidioapi modules as described in MIGRATION_GUIDE.md
            and uncomment the initialization code below.
        """
        print("[TidioConnector] Connecting to Tidio platform...")

        # TODO: Initialize TidioAPIClient from connectors/tidio/web/
        # from .web.client import TidioAPIClient
        # self._api_client = TidioAPIClient(self.config)

        # TODO: Initialize WebSocketClient from connectors/tidio/websocket/
        # from .websocket import WebSocketClient
        # self._ws_client = WebSocketClient(self.config)
        # await self._ws_client.connect()

        # TODO: Initialize WebSocketOperations
        # from .websocket import WebSocketOperations
        # self._ws_operations = WebSocketOperations(self._ws_client, self.config, self._api_client)

        # TODO: Initialize TidioTagSync
        # from .web.tag_sync import TidioTagSync
        # self._tag_sync = TidioTagSync(self._api_client)

        self._connected = True
        print("[TidioConnector] Connected successfully (stub mode).")
        print("[TidioConnector] NOTE: Copy tidioapi modules for full functionality.")
        print("[TidioConnector] See connectors/tidio/MIGRATION_GUIDE.md for instructions.")

    async def disconnect(self) -> None:
        """Gracefully disconnect from Tidio.

        Closes the WebSocket connection and cleans up resources.
        Any pending messages in the queue are discarded.
        """
        print("[TidioConnector] Disconnecting from Tidio...")

        # TODO: Close WebSocket connection
        # if self._ws_client:
        #     await self._ws_client.disconnect()

        # Clear the message queue
        while not self._message_queue.empty():
            try:
                self._message_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        self._connected = False
        print("[TidioConnector] Disconnected.")

    async def send_message(
        self,
        visitor_id: str,
        text: str,
        conversation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Send a message to a visitor via Tidio's WebSocket.

        Delegates to the underlying WebSocketOperations to handle
        the actual message delivery through Tidio's real-time protocol.
        The message is formatted according to Tidio's requirements and
        sent through the active WebSocket connection.

        Args:
            visitor_id: The Tidio visitor ID to send to.
            text: The message text to send. Markdown formatting is supported
                but will be sanitized by Tidio.
            conversation_id: Optional conversation/stream ID. If not provided,
                the connector will resolve it from the visitor's active session.
            metadata: Optional metadata dict for additional context (e.g.,
                message source, AI confidence scores).

        Returns:
            True if the message was sent successfully, False otherwise.

        Note:
            Currently a stub. Implement by copying tidioapi modules.
        """
        print(f"[TidioConnector] SEND to {visitor_id}: {text}")

        # TODO: Delegate to WebSocketOperations.send_message()
        # if self._ws_operations:
        #     # Build the Tidio-native message format
        #     tidio_msg = {
        #         "visitor_id": visitor_id,
        #         "text": text,
        #         "conversation_id": conversation_id,
        #         "metadata": metadata,
        #     }
        #     return await self._ws_operations.send_message(text)

        print("[TidioConnector] WARNING: send_message is a stub. Copy tidioapi modules for functionality.")
        return False

    async def receive_messages(self) -> AsyncIterator[BaseMessage]:
        """Async generator yielding incoming messages from Tidio.

        Listens to Tidio's WebSocket for real-time visitor messages
        and yields them as unified BaseMessage objects. The messages
        are converted from Tidio's native format using the adapter.

        The generator runs until disconnect() is called or the
        WebSocket connection is lost.

        Yields:
            BaseMessage objects representing incoming visitor messages.

        Note:
            Currently a stub. Implement by copying tidioapi modules.
        """
        print("[TidioConnector] Listening for incoming messages...")

        # TODO: Wire up the WebSocket message handler to self._message_queue
        # The WebSocketEventHandler.on_message() should convert native
        # messages via tidio_message_to_base() and put them in the queue.

        while self._connected:
            try:
                msg = await asyncio.wait_for(self._message_queue.get(), timeout=1.0)
                yield msg
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break

        print("[TidioConnector] Stopped listening for messages.")

    async def fetch_conversation(
        self, visitor_id: str, limit: int = 100
    ) -> Optional[BaseSession]:
        """Fetch conversation history for a visitor from Tidio's REST API.

        Uses TidioAPIClient to retrieve the full conversation history
        and converts it to a platform-agnostic BaseSession. Messages
        are converted from Tidio's native format to BaseMessage.

        Args:
            visitor_id: The Tidio visitor ID.
            limit: Maximum number of recent messages to retrieve.
                Defaults to 100.

        Returns:
            A BaseSession containing the conversation history,
            or None if no conversation exists or the API call fails.

        Note:
            Currently a stub. Implement by copying tidioapi modules.
        """
        print(f"[TidioConnector] Fetching conversation for {visitor_id} (limit={limit})")

        # TODO: Use TidioAPIClient to fetch conversation
        # if self._api_client:
        #     raw_messages = await self._api_client.fetch_messages(visitor_id, limit)
        #     base_messages = [tidio_message_to_base(m, visitor_id) for m in raw_messages]
        #     return BaseSession(
        #         session_id=f"tidio_{visitor_id}",
        #         visitor_id=visitor_id,
        #         messages=base_messages,
        #     )

        print("[TidioConnector] WARNING: fetch_conversation is a stub.")
        return None

    async def fetch_visitor_info(self, visitor_id: str) -> Optional[VisitorInfo]:
        """Fetch visitor profile from Tidio's REST API.

        Uses TidioAPIClient to retrieve the visitor's profile data
        including name, email, location, and any custom properties.

        Args:
            visitor_id: The Tidio visitor ID.

        Returns:
            A VisitorInfo with the visitor's profile data,
            or None if the visitor is not found or the API call fails.

        Note:
            Currently a stub. Implement by copying tidioapi modules.
        """
        print(f"[TidioConnector] Fetching visitor info for {visitor_id}")

        # TODO: Use TidioAPIClient to fetch visitor info
        # if self._api_client:
        #     raw_info = await self._api_client.fetch_visitor_info(visitor_id)
        #     if raw_info:
        #         return VisitorInfo(
        #             visitor_id=visitor_id,
        #             name=raw_info.get("name", "Anonymous"),
        #             email=raw_info.get("email", "unknown"),
        #             country=raw_info.get("country", "unknown"),
        #             city=raw_info.get("city", "unknown"),
        #             platform_data=raw_info,
        #         )

        print("[TidioConnector] WARNING: fetch_visitor_info is a stub.")
        return None

    async def send_typing_indicator(
        self, visitor_id: str, is_typing: bool = True
    ) -> None:
        """Send or stop typing indicator for a visitor conversation.

        Delegates to the WebSocket typing indicator manager to show
        or hide the "typing..." indicator in the visitor's chat widget.

        Args:
            visitor_id: The Tidio visitor ID.
            is_typing: True to start showing typing indicator,
                False to stop.

        Note:
            Currently a stub. Implement by copying tidioapi modules.
        """
        state = "typing" if is_typing else "stopped typing"
        print(f"[TidioConnector] {state} for {visitor_id}")

        # TODO: Delegate to WebSocket typing operations
        # if is_typing:
        #     await send_typing_indicator(self._ws_client, visitor_id, self.config)
        # else:
        #     await stop_typing_for_visitor(self._ws_client, visitor_id, self.config)

    async def transfer_to_human(self, visitor_id: str, reason: str = "") -> bool:
        """Transfer a conversation from the bot to a human operator.

        Uses the WebSocket transfer operation to reassign the visitor's
        conversation from the bot operator to a human operator. This
        triggers the human operator handoff flow in Tidio.

        Args:
            visitor_id: The Tidio visitor ID to transfer.
            reason: Optional reason for the transfer (logged but
                not displayed to the visitor).

        Returns:
            True if the transfer was successful, False otherwise.

        Note:
            Currently a stub. Implement by copying tidioapi modules.
        """
        print(f"[TidioConnector] Transfer to human for {visitor_id}: {reason}")

        # TODO: Use WebSocketOperations transfer
        # if self._ws_operations:
        #     return await self._ws_operations.transfer_to_human(visitor_id, reason)

        print("[TidioConnector] WARNING: transfer_to_human is a stub.")
        return False

    async def sync_tags(self, visitor_id: str, tags: List[Dict[str, Any]]) -> bool:
        """Sync classification tags to a visitor's Tidio profile.

        Uses TidioTagSync to update the visitor's tags in Tidio.
        Tags are used for visitor segmentation and analytics.

        Args:
            visitor_id: The Tidio visitor ID.
            tags: List of tag dictionaries, each with at least
                a "name" key. Example: [{"name": "high-intent"}, {"name": "pricing"}]

        Returns:
            True if tags were synced successfully, False otherwise.

        Note:
            Currently a stub. Implement by copying tidioapi modules.
        """
        print(f"[TidioConnector] Sync tags for {visitor_id}: {tags}")

        # TODO: Use TidioTagSync
        # if self._tag_sync:
        #     return await self._tag_sync.sync_tags(visitor_id, tags)

        print("[TidioConnector] WARNING: sync_tags is a stub.")
        return False
