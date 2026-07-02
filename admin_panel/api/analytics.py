"""Analytics dashboard API."""
from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

analytics_bp = Blueprint("analytics", __name__)


def _get_db():
    """Get database instance."""
    from core.db.connection import get_database
    return get_database()


@analytics_bp.route("/overview", methods=["GET"])
def overview():
    """Summary statistics for dashboard."""
    try:
        db = _get_db()
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        with db.get_session() as session:
            total_conversations = session.conversations.count_documents({})
            total_visitors = session.visitor_data.count_documents({})
            total_tags = session.tags.count_documents({})
            total_errors = session.error_logs.count_documents({})
            today_conversations = session.conversations.count_documents({
                "last_message_timestamp": {"$gte": today_start}
            })

        # Also count admin panel chats
        admin_chats = 0
        try:
            admin_chats = db.admin_chat_conversations.count_documents({})
        except Exception:
            pass

        return jsonify({
            "total_conversations": total_conversations,
            "total_visitors": total_visitors,
            "total_tags": total_tags,
            "total_errors": total_errors,
            "today_conversations": today_conversations,
            "admin_chats": admin_chats,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@analytics_bp.route("/daily", methods=["GET"])
def daily_reports():
    """Daily report data from dailyReports collection."""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 30))
        per_page = min(per_page, 100)

        db = _get_db()
        with db.get_session() as session:
            total = session.dailyReports.count_documents({})
            reports = list(
                session.dailyReports.find()
                .sort("date", -1)
                .skip((page - 1) * per_page)
                .limit(per_page)
            )

        result = []
        for doc in reports:
            result.append({
                "_id": str(doc.get("_id", "")),
                "date": doc.get("date", ""),
                "total_visitors_active": doc.get("total_visitors_active", 0),
                "total_questions": doc.get("total_questions", 0),
                "captcha_counts": doc.get("captcha_counts", {}),
                "tag_counts": doc.get("tag_counts", {}),
                "use_case_counts": doc.get("use_case_counts", {}),
                "top_target_urls": doc.get("top_target_urls", []),
                "generated_at": doc.get("generated_at", "").isoformat() if isinstance(doc.get("generated_at"), datetime) else str(doc.get("generated_at", "")),
            })

        return jsonify({
            "reports": result,
            "total": total,
            "page": page,
            "per_page": per_page,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@analytics_bp.route("/tags-summary", methods=["GET"])
def tags_summary():
    """Tag distribution summary."""
    try:
        db = _get_db()
        with db.get_session() as session:
            pipeline = [
                {"$unwind": "$profile.needs.tags"},
                {"$group": {
                    "_id": "$profile.needs.tags.tag_name",
                    "count": {"$sum": 1}
                }},
                {"$sort": {"count": -1}},
                {"$limit": 20}
            ]
            results = list(session.visitor_data.aggregate(pipeline))

        return jsonify({
            "tags": [{"tag_name": r["_id"], "count": r["count"]} for r in results if r["_id"]],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
