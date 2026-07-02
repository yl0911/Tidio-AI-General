"""Step 0: Conversation Synchronization.

Generalized version that works with any BaseConnector.
Syncs conversation data to MongoDB BEFORE the rest of correlation runs.
Stores both raw data and normalized message format.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple, TYPE_CHECKING

from core.logging import log
from core.db.connection import get_database

if TYPE_CHECKING:
    from connectors.base import BaseConnector
    from ai.infrastructure.step_tracker import CorrelationStepTracker


class ConversationSync:
    """Step 0: Sync conversation from platform to MongoDB.

    Generalized version that uses BaseConnector instead of TidioAPIClient.

    This runs BEFORE the rest of correlation and ensures:
    - New visitors get full conversation history stored
    - Existing visitors get only new messages appended
    - Both raw data and normalized format are stored
    """

    def __init__(
        self,
        operator_bot_id: int = 0,
        operator_joyce_id: int = 0,
        operator_lola_id: int = 0,
        config: Optional[Any] = None
    ):
        """Initialize conversation sync.

        Args:
            operator_bot_id: Bot operator ID for classification
            operator_joyce_id: Joyce operator ID (0 if not applicable)
            operator_lola_id: Lola operator ID (0 if not applicable)
            config: Optional config object
        """
        self.operator_bot_id = operator_bot_id
        self.operator_joyce_id = operator_joyce_id
        self.operator_lola_id = operator_lola_id
        self.config = config
        self.db = None

    def _get_db(self):
        """Get database connection (lazy load)."""
        if self.db is None:
            self.db = get_database()
        return self.db

    async def sync_conversation(
        self,
        visitor_id: str,
        connector: 'BaseConnector',
        visitor_email: Optional[str] = None,
        visitor_name: Optional[str] = None,
        tracker: Optional['CorrelationStepTracker'] = None
    ) -> Tuple[bool, List[Dict[str, Any]]]:
        """Sync conversation for a visitor using the platform connector.

        Args:
            visitor_id: Visitor ID
            connector: BaseConnector instance to fetch conversation
            visitor_email: Optional visitor email
            visitor_name: Optional visitor name
            tracker: Optional step tracker for logging

        Returns:
            Tuple of (sync_success, normalized_messages)
        """
        try:
            if tracker:
                tracker.log(
                    "SYNC-START",
                    "Step 0: Fetching conversation via connector",
                    f"Visitor: {visitor_id[:12]}..."
                )

            # Fetch conversation using the connector's fetch_messages method
            raw_messages = await connector.fetch_messages(visitor_id)

            if not raw_messages:
                if tracker:
                    tracker.log(
                        "SYNC-SKIP",
                        "No messages in conversation",
                        f"Visitor: {visitor_id[:12]}..."
                    )
                return True, []

            # Also try to get visitor info for enrichment
            if not visitor_email or not visitor_name:
                try:
                    visitor_info = await connector.fetch_visitor_info(visitor_id)
                    if visitor_info:
                        if not visitor_email and visitor_info.email != "unknown":
                            visitor_email = visitor_info.email
                        if not visitor_name and visitor_info.name != "Anonymous":
                            visitor_name = visitor_info.name
                except Exception:
                    pass  # Non-critical, continue with defaults

            # Normalize messages
            normalized_messages = [self._normalize_message(msg) for msg in raw_messages]

            # Save to MongoDB
            db = self._get_db()
            collection = db.get_collection('conversations')
            existing = collection.find_one({"_id": visitor_id})

            now = datetime.now(timezone.utc)

            if existing:
                sync_result = self._append_new_messages(
                    collection=collection,
                    visitor_id=visitor_id,
                    existing_doc=existing,
                    normalized_messages=normalized_messages,
                    now=now,
                    tracker=tracker
                )
            else:
                sync_result = self._create_new_conversation(
                    collection=collection,
                    visitor_id=visitor_id,
                    visitor_email=visitor_email,
                    visitor_name=visitor_name,
                    normalized_messages=normalized_messages,
                    now=now,
                    tracker=tracker
                )

            return True, normalized_messages

        except Exception as e:
            log.error(
                "[SYNC] Step 0 failed",
                f"Error: {str(e)[:80]}",
                visitor_id=visitor_id
            )
            if tracker:
                tracker.log(
                    "SYNC-ERROR",
                    f"Step 0 failed: {str(e)[:50]}",
                    "Continuing with correlation..."
                )
            return False, []

    def _normalize_message(self, raw_msg: Dict[str, Any]) -> Dict[str, Any]:
        """Convert raw message to normalized format.

        Handles both platform-native format and the unified BaseMessage dict format.
        """
        # Handle unified format from connector.fetch_messages()
        if 'text' in raw_msg:
            return {
                "type": raw_msg.get('type', 'visitor'),
                "text": raw_msg.get('text', ''),
                "timestamp": raw_msg.get('timestamp', 0),
                "operator_id": raw_msg.get('operator_id'),
                "content_type": "text",
                "raw": raw_msg.get('raw', raw_msg)
            }

        # Handle Tidio-style nested format (for backward compatibility)
        timestamp = raw_msg.get('time_sent', 0)
        msg_type = raw_msg.get('type', 'unknown')
        operator_id = raw_msg.get('operator_id')

        sender_type = self._get_sender_type(msg_type, operator_id)

        text = ""
        content_type = "unknown"
        message_content = raw_msg.get('message', {})

        if isinstance(message_content, dict):
            content_type = message_content.get('type', 'text')
            if content_type == 'text':
                text = message_content.get('message', '')
            elif content_type == 'url':
                url = message_content.get('url', '')
                title = message_content.get('title', '')
                text = f"[URL: {title}] {url}" if title else f"[URL] {url}"
            elif content_type == 'file':
                text = f"[FILE] {message_content.get('name', 'file')}"
            else:
                text = message_content.get('message', '') or f"[{content_type.upper()}]"
        elif isinstance(message_content, str):
            text = message_content
            content_type = 'text'

        return {
            "type": sender_type,
            "text": text,
            "timestamp": timestamp,
            "operator_id": operator_id if operator_id and operator_id > 0 else None,
            "content_type": content_type,
            "raw": raw_msg
        }

    def _get_sender_type(self, msg_type: str, operator_id: Optional[int]) -> str:
        """Determine sender type from message type and operator ID."""
        if msg_type in ('log', 'operatorNotification', 'system'):
            return 'system'
        if not operator_id or operator_id == 0:
            return 'visitor'
        if operator_id == self.operator_bot_id:
            return 'bot'
        if operator_id in (self.operator_joyce_id, self.operator_lola_id):
            return 'support'
        return 'support'

    def _append_new_messages(
        self,
        collection,
        visitor_id: str,
        existing_doc: Dict[str, Any],
        normalized_messages: List[Dict[str, Any]],
        now: datetime,
        tracker: Optional['CorrelationStepTracker'] = None
    ) -> Dict[str, Any]:
        """Append only new messages to existing conversation."""
        last_stored_ts = existing_doc.get('last_message_timestamp', 0)

        new_messages = [
            msg for msg in normalized_messages
            if msg.get('timestamp', 0) > last_stored_ts
        ]

        if not new_messages:
            if tracker:
                tracker.log("SYNC-SKIP", "No new messages to sync", f"Last stored: {last_stored_ts}")
            return {'synced_count': 0, 'last_timestamp': last_stored_ts}

        new_counts = self._calculate_message_counts(new_messages)
        latest_ts = max(msg.get('timestamp', 0) for msg in new_messages)

        update_doc = {
            "$push": {"messages": {"$each": new_messages}},
            "$inc": {
                "message_counts.total": new_counts['total'],
                "message_counts.visitor": new_counts['visitor'],
                "message_counts.bot": new_counts['bot'],
                "message_counts.support": new_counts['support'],
                "message_counts.system": new_counts['system']
            },
            "$set": {
                "last_message_timestamp": latest_ts,
                "updated_at": now
            }
        }

        collection.update_one({"_id": visitor_id}, update_doc)

        if tracker:
            tracker.log(
                "SYNC-APPEND",
                f"Appended {len(new_messages)} new messages",
                f"Total now: {existing_doc.get('message_counts', {}).get('total', 0) + len(new_messages)}"
            )

        log.correlation(
            "[SYNC] Appended messages to conversation",
            f"+{len(new_messages)} new | Visitor: {visitor_id[:12]}...",
            visitor_id=visitor_id
        )

        return {'synced_count': len(new_messages), 'last_timestamp': latest_ts}

    def _create_new_conversation(
        self,
        collection,
        visitor_id: str,
        visitor_email: Optional[str],
        visitor_name: Optional[str],
        normalized_messages: List[Dict[str, Any]],
        now: datetime,
        tracker: Optional['CorrelationStepTracker'] = None
    ) -> Dict[str, Any]:
        """Create new conversation document with all messages."""
        counts = self._calculate_message_counts(normalized_messages)

        timestamps = [msg.get('timestamp', 0) for msg in normalized_messages if msg.get('timestamp')]
        first_ts = min(timestamps) if timestamps else 0
        last_ts = max(timestamps) if timestamps else 0

        document = {
            "$set": {
                "conversation_id": visitor_id,
                "visitor_id": visitor_id,
                "visitor_email": visitor_email or "unknown",
                "visitor_name": visitor_name or "Anonymous",
                "messages": normalized_messages,
                "message_counts": counts,
                "first_message_timestamp": first_ts,
                "last_message_timestamp": last_ts,
                "updated_at": now
            },
            "$setOnInsert": {
                "created_at": now
            }
        }

        collection.update_one(
            {"_id": visitor_id},
            document,
            upsert=True
        )

        if tracker:
            tracker.log(
                "SYNC-CREATE",
                f"Created new conversation with {len(normalized_messages)} messages",
                f"Bot: {counts['bot']}, Support: {counts['support']}, Visitor: {counts['visitor']}"
            )

        log.correlation(
            "[SYNC] Created new conversation",
            f"{len(normalized_messages)} messages | Visitor: {visitor_id[:12]}...",
            visitor_id=visitor_id
        )

        return {'synced_count': len(normalized_messages), 'last_timestamp': last_ts}

    def _calculate_message_counts(self, messages: List[Dict[str, Any]]) -> Dict[str, int]:
        """Calculate message counts by sender type."""
        counts = {
            'total': len(messages),
            'visitor': 0,
            'bot': 0,
            'support': 0,
            'system': 0
        }

        for msg in messages:
            sender_type = msg.get('type', 'visitor')
            if sender_type in counts:
                counts[sender_type] += 1

        return counts


__all__ = ["ConversationSync"]