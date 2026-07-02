"""Visitor profiles API."""
from __future__ import annotations

from datetime import datetime

from bson import ObjectId
from flask import Blueprint, jsonify, request

visitors_bp = Blueprint("visitors", __name__)


def _get_db():
    """Get database instance."""
    from core.db.connection import get_database
    return get_database()


def _serialize_visitor(doc: dict) -> dict:
    """Serialize a visitor document for JSON response."""
    profile = doc.get("profile", {})
    needs = profile.get("needs", {})
    tags = needs.get("tags", [])

    return {
        "_id": str(doc.get("_id", "")),
        "visitor_id": doc.get("visitor_id", str(doc.get("_id", ""))),
        "name": profile.get("name", ""),
        "email": doc.get("email", profile.get("email", "")),
        "country": profile.get("country", ""),
        "company": profile.get("company", ""),
        "tags_count": len(tags),
        "tags": [t.get("tag_name", "") if isinstance(t, dict) else str(t) for t in tags],
        "updated_at": doc.get("updated_at", "").isoformat() if isinstance(doc.get("updated_at"), datetime) else str(doc.get("updated_at", "")),
    }


@visitors_bp.route("/", methods=["GET"])
def list_visitors():
    """Paginated list of visitors."""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        per_page = min(per_page, 100)

        db = _get_db()
        with db.get_session() as session:
            total = session.visitor_data.count_documents({})
            visitors = list(
                session.visitor_data.find()
                .sort("updated_at", -1)
                .skip((page - 1) * per_page)
                .limit(per_page)
            )

        return jsonify({
            "visitors": [_serialize_visitor(v) for v in visitors],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page if per_page > 0 else 0,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@visitors_bp.route("/<visitor_id>", methods=["GET"])
def get_visitor(visitor_id):
    """Get full visitor profile."""
    try:
        db = _get_db()
        with db.get_session() as session:
            # Try ObjectId first, then visitor_id field
            try:
                doc = session.visitor_data.find_one({"_id": ObjectId(visitor_id)})
            except Exception:
                doc = session.visitor_data.find_one({"visitor_id": visitor_id})

        if not doc:
            return jsonify({"error": f"Visitor '{visitor_id}' not found"}), 404

        result = _serialize_visitor(doc)
        result["profile"] = doc.get("profile", {})
        result["raw_data"] = doc.get("raw_data", {})

        # Serialize datetime fields in profile
        for key in ["created_at", "updated_at", "last_seen"]:
            val = result.get(key) or result.get("profile", {}).get(key)
            if isinstance(val, datetime):
                if key in result:
                    result[key] = val.isoformat()

        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
