"""Chat API - Direct AI chat from the admin panel."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from flask import Blueprint, jsonify, request

chat_bp = Blueprint("chat", __name__)

# In-memory conversation storage
# Structure: { conversation_id: [ {role, content, timestamp}, ... ] }
_conversations: Dict[str, List[Dict[str, Any]]] = {}

# Optional config reference (set lazily)
_config = None


def _get_config():
    """Get the application config, loading it if necessary."""
    global _config
    if _config is None:
        from core.config import load_config
        _config = load_config("config.yaml")
    return _config


def call_ai_sync(messages: List[Dict[str, str]], config: Any, instructions: Optional[str] = None) -> Optional[str]:
    """Call AI client synchronously from Flask.

    Creates a fresh event loop for each request to avoid conflicts
    with Flask's synchronous request handling.
    """
    from ai.client import AIClient

    async def _call():
        client = AIClient(config)
        await client.initialize()
        result = await client.call_chat_completion(messages, instructions=instructions)
        await client.close()
        return result

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_call())
    finally:
        loop.close()


def _load_system_prompt() -> str:
    """Load the system prompt from MongoDB or local file."""
    # Try MongoDB first
    try:
        from core.db.connection import get_database
        db_conn = get_database()
        if db_conn is not None:
            doc = db_conn.db.sources.find_one({"type": "bot_main"})
            if doc and doc.get("content"):
                return doc["content"]
    except Exception:
        pass

    # Fallback to local file
    try:
        from pathlib import Path
        prompt_path = Path(__file__).parent.parent.parent / "ai" / "bot" / "prompts" / "prompt.md"
        if prompt_path.exists():
            return prompt_path.read_text(encoding="utf-8")
    except Exception:
        pass

    # Default fallback
    return "You are a helpful customer service assistant. Answer questions clearly and professionally."

def _save_to_mongodb(conversation_id: str, messages: List[Dict[str, Any]]):
    """Persist conversation to both admin_chat_conversations and main conversations collection."""
    try:
        from core.db.connection import get_database
        db_conn = get_database()
        if db_conn is None:
            print("[Chat-Save] ERROR: database is None")
            return

        # Get raw PyMongo database
        db = db_conn.db
        now = datetime.now(timezone.utc)

        # 1. Save to admin_chat_conversations (original format)
        r1 = db.admin_chat_conversations.update_one(
            {"conversation_id": conversation_id},
            {"$set": {
                "conversation_id": conversation_id,
                "messages": messages,
                "updated_at": now,
            }},
            upsert=True,
        )
        print(f"[Chat-Save] admin_chat_conversations: matched={r1.matched_count}, upserted={r1.upserted_id}")

        # 2. Save to main conversations collection (compatible format for dashboard)
        user_count = sum(1 for m in messages if m.get("role") == "user")
        bot_count = sum(1 for m in messages if m.get("role") == "assistant")

        timestamps = [m.get("timestamp", "") for m in messages if m.get("timestamp")]
        first_ts = timestamps[0] if timestamps else now.isoformat()
        last_ts = timestamps[-1] if timestamps else now.isoformat()

        conv_messages = []
        for m in messages:
            conv_messages.append({
                "type": "visitor" if m.get("role") == "user" else "bot",
                "text": m.get("content", ""),
                "timestamp": m.get("timestamp", ""),
            })

        r2 = db.conversations.update_one(
            {"_id": conversation_id},
            {"$set": {
                "visitor_id": conversation_id,
                "visitor": {"name": "Admin Chat", "email": "admin@local"},
                "messages": conv_messages,
                "stats": {
                    "total": len(messages),
                    "visitor": user_count,
                    "bot": bot_count,
                },
                "timestamps": {
                    "created_at": first_ts,
                    "updated_at": now.isoformat(),
                    "first_message": first_ts,
                    "last_message": last_ts,
                },
                "last_message_timestamp": now,
                "source": "admin_panel",
            }},
            upsert=True,
        )
        print(f"[Chat-Save] conversations: matched={r2.matched_count}, upserted={r2.upserted_id}")
    except Exception as e:
        print(f"[Chat-Save] ERROR: {e}")
        import traceback
        traceback.print_exc()


@chat_bp.route("/api/chat", methods=["POST"])
def chat_send():
    """Send a message to the AI and get a response.

    Request JSON: { "message": "...", "conversation_id": "..." (optional) }
    Response JSON: { "response": "...", "conversation_id": "..." }
    """
    data = request.get_json(force=True, silent=True) or {}
    user_message = (data.get("message") or "").strip()
    conversation_id = data.get("conversation_id") or str(uuid.uuid4())

    if not user_message:
        return jsonify({"error": "Message is required"}), 400

    # Initialize conversation if needed
    if conversation_id not in _conversations:
        _conversations[conversation_id] = []

    # Add user message to history
    _conversations[conversation_id].append({
        "role": "user",
        "content": user_message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    # Load system prompt
    system_prompt = _load_system_prompt()

    # Build messages for the AI (just role + content, no timestamp)
    ai_messages = [
        {"role": m["role"], "content": m["content"]}
        for m in _conversations[conversation_id]
    ]

    # Call AI synchronously with system prompt
    try:
        config = _get_config()
        response_text = call_ai_sync(ai_messages, config, system_prompt)
    except Exception as e:
        return jsonify({
            "error": f"AI call failed: {str(e)}",
            "conversation_id": conversation_id,
        }), 500

    if response_text is None:
        response_text = "I'm sorry, I couldn't generate a response. Please try again."

    # Add assistant response to history
    _conversations[conversation_id].append({
        "role": "assistant",
        "content": response_text,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    # Optionally persist to MongoDB
    _save_to_mongodb(conversation_id, _conversations[conversation_id])

    return jsonify({
        "response": response_text,
        "conversation_id": conversation_id,
    })


@chat_bp.route("/api/chat/history/<conversation_id>", methods=["GET"])
def chat_history(conversation_id: str):
    """Return the conversation history for a given conversation ID.

    Response JSON: { "conversation_id": "...", "messages": [ ... ] }
    """
    messages = _conversations.get(conversation_id, [])

    # If not in memory, try MongoDB
    if not messages:
        try:
            from core.db.connection import get_database
            db_conn = get_database()
            if db_conn is not None:
                doc = db_conn.db.admin_chat_conversations.find_one(
                    {"conversation_id": conversation_id}
                )
                if doc:
                    messages = doc.get("messages", [])
                    _conversations[conversation_id] = messages
        except Exception:
            pass

    return jsonify({
        "conversation_id": conversation_id,
        "messages": messages,
    })


@chat_bp.route("/api/chat/clear/<conversation_id>", methods=["POST"])
def chat_clear(conversation_id: str):
    """Clear a conversation from memory and optionally from MongoDB.

    Response JSON: { "status": "cleared", "conversation_id": "..." }
    """
    _conversations.pop(conversation_id, None)

    # Also remove from MongoDB if present
    try:
        from core.db.connection import get_database
        db_conn = get_database()
        if db_conn is not None:
            db_conn.db.admin_chat_conversations.delete_one(
                {"conversation_id": conversation_id}
            )
    except Exception:
        pass

    return jsonify({
        "status": "cleared",
        "conversation_id": conversation_id,
    })
