"""Error logs API."""
from __future__ import annotations

from datetime import datetime

from flask import Blueprint, jsonify, request

errors_bp = Blueprint("errors", __name__)


def _get_db():
    """Get database instance."""
    from core.db.connection import get_database
    return get_database()


def _serialize_error(doc: dict) -> dict:
    """Serialize an error log document for JSON response."""
    return {
        "_id": str(doc.get("_id", "")),
        "error_type": doc.get("error_type", ""),
        "error_code": doc.get("error_code", ""),
        "severity": doc.get("severity", "error"),
        "message": doc.get("message", ""),
        "component": doc.get("component", ""),
        "visitor_id": doc.get("visitor_id", ""),
        "details": doc.get("details", {}),
        "resolved": doc.get("resolved", False),
        "timestamp": doc.get("timestamp", "").isoformat() if isinstance(doc.get("timestamp"), datetime) else str(doc.get("timestamp", "")),
    }


@errors_bp.route("/", methods=["GET"])
def list_errors():
    """Paginated list of recent errors."""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        per_page = min(per_page, 100)

        # Optional filters
        severity = request.args.get("severity")
        error_type = request.args.get("error_type")
        resolved = request.args.get("resolved")

        query = {}
        if severity:
            query["severity"] = severity
        if error_type:
            query["error_type"] = error_type
        if resolved is not None:
            query["resolved"] = resolved.lower() == "true"

        db = _get_db()
        with db.get_session() as session:
            total = session.error_logs.count_documents(query)
            errors = list(
                session.error_logs.find(query)
                .sort("timestamp", -1)
                .skip((page - 1) * per_page)
                .limit(per_page)
            )

        return jsonify({
            "errors": [_serialize_error(e) for e in errors],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page if per_page > 0 else 0,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@errors_bp.route("/stats", methods=["GET"])
def error_stats():
    """Error statistics by type and severity."""
    try:
        db = _get_db()
        with db.get_session() as session:
            # Count by severity
            severity_pipeline = [
                {"$group": {
                    "_id": "$severity",
                    "count": {"$sum": 1}
                }},
                {"$sort": {"count": -1}}
            ]
            severity_counts = {
                r["_id"]: r["count"]
                for r in session.error_logs.aggregate(severity_pipeline)
                if r["_id"]
            }

            # Count by error_type
            type_pipeline = [
                {"$group": {
                    "_id": "$error_type",
                    "count": {"$sum": 1}
                }},
                {"$sort": {"count": -1}},
                {"$limit": 10}
            ]
            type_counts = {
                r["_id"]: r["count"]
                for r in session.error_logs.aggregate(type_pipeline)
                if r["_id"]
            }

            # Count by component
            component_pipeline = [
                {"$group": {
                    "_id": "$component",
                    "count": {"$sum": 1}
                }},
                {"$sort": {"count": -1}},
                {"$limit": 10}
            ]
            component_counts = {
                r["_id"]: r["count"]
                for r in session.error_logs.aggregate(component_pipeline)
                if r["_id"]
            }

            total = session.error_logs.count_documents({})
            unresolved = session.error_logs.count_documents({"resolved": False})

        return jsonify({
            "total": total,
            "unresolved": unresolved,
            "by_severity": severity_counts,
            "by_type": type_counts,
            "by_component": component_counts,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
