"""Conversation browsing API."""
from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId
from flask import Blueprint, jsonify, request

conversations_bp = Blueprint("conversations", __name__)


def _get_db():
    """Get database instance."""
    from core.db.connection import get_database
    return get_database()


def _serialize_conversation(doc: dict) -> dict:
    """Serialize a conversation document for JSON response."""
    # Handle both original format (message_counts) and admin panel format (stats)
    msg_counts = doc.get("message_counts", doc.get("stats", {}))
    ts = doc.get("timestamps", {})

    return {
        "_id": str(doc.get("_id", "")),
        "visitor_id": doc.get("visitor_id", ""),
        "visitor_name": doc.get("visitor", {}).get("name", "") if isinstance(doc.get("visitor"), dict) else doc.get("visitor_name", ""),
        "visitor_email": doc.get("visitor_email", doc.get("visitor", {}).get("email", "") if isinstance(doc.get("visitor"), dict) else ""),
        "source": doc.get("source", "bot"),
        "message_counts": {
            "total": msg_counts.get("total", 0),
            "bot": msg_counts.get("bot", 0),
            "support": msg_counts.get("support", msg_counts.get("visitor", 0)),
        },
        "last_message_timestamp": doc.get("last_message_timestamp", ts.get("last_message", "")).isoformat() if isinstance(doc.get("last_message_timestamp", ts.get("last_message", "")), datetime) else str(doc.get("last_message_timestamp", ts.get("last_message", ""))),
        "first_message_timestamp": doc.get("first_message_timestamp", ts.get("first_message", "")).isoformat() if isinstance(doc.get("first_message_timestamp", ts.get("first_message", "")), datetime) else str(doc.get("first_message_timestamp", ts.get("first_message", ""))),
        "created_at": doc.get("created_at", ts.get("created_at", "")).isoformat() if isinstance(doc.get("created_at", ts.get("created_at", "")), datetime) else str(doc.get("created_at", ts.get("created_at", ""))),
    }


@conversations_bp.route("/", methods=["GET"])
def list_conversations():
    """Paginated list of conversations."""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        per_page = min(per_page, 100)  # Cap at 100

        db = _get_db()
        with db.get_session() as session:
            total = session.conversations.count_documents({})
            conversations = list(
                session.conversations.find(
                    {},
                    {"messages": 0, "raw_api_data": 0}  # Exclude heavy fields
                )
                .sort("last_message_timestamp", -1)
                .skip((page - 1) * per_page)
                .limit(per_page)
            )

        return jsonify({
            "conversations": [_serialize_conversation(c) for c in conversations],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page if per_page > 0 else 0,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@conversations_bp.route("/<conv_id>", methods=["GET"])
def get_conversation(conv_id):
    """Get full conversation detail with all messages."""
    try:
        db = _get_db()
        with db.get_session() as session:
            # Try ObjectId first (normal conversations), fall back to string (admin panel UUIDs)
            try:
                query_id = ObjectId(conv_id)
            except Exception:
                query_id = conv_id

            doc = session.conversations.find_one({"_id": query_id})

        if not doc:
            return jsonify({"error": f"Conversation '{conv_id}' not found"}), 404

        result = _serialize_conversation(doc)
        result["messages"] = doc.get("messages", [])

        # Serialize message timestamps
        for msg in result["messages"]:
            if isinstance(msg.get("timestamp"), datetime):
                msg["timestamp"] = msg["timestamp"].isoformat()

        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@conversations_bp.route("/stats", methods=["GET"])
def conversation_stats():
    """Quick conversation statistics."""
    try:
        db = _get_db()
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        with db.get_session() as session:
            total = session.conversations.count_documents({})
            today_count = session.conversations.count_documents({
                "last_message_timestamp": {"$gte": today_start}
            })

        return jsonify({
            "total_conversations": total,
            "today_conversations": today_count,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
