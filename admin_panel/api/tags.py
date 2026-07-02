"""Tag management API - CRUD for tags collection."""
from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId
from flask import Blueprint, jsonify, request

tags_bp = Blueprint("tags", __name__)


def _get_db():
    """Get database instance."""
    from core.db.connection import get_database
    return get_database()


def _serialize_tag(doc: dict) -> dict:
    """Serialize a tag document for JSON response."""
    return {
        "_id": str(doc.get("_id", "")),
        "tag_name": doc.get("tag_name", ""),
        "category": doc.get("category", ""),
        "priority": doc.get("priority", 0),
        "keywords": doc.get("keywords", []),
        "description": doc.get("description", ""),
        "color": doc.get("color", ""),
        "active": doc.get("active", True),
        "updated_at": doc.get("updated_at", "").isoformat() if isinstance(doc.get("updated_at"), datetime) else str(doc.get("updated_at", "")),
        "created_at": doc.get("created_at", "").isoformat() if isinstance(doc.get("created_at"), datetime) else str(doc.get("created_at", "")),
    }


@tags_bp.route("/", methods=["GET"])
def list_tags():
    """List all tags."""
    try:
        db = _get_db()
        with db.get_session() as session:
            tags = list(session.tags.find().sort("priority", -1))

        return jsonify({
            "tags": [_serialize_tag(t) for t in tags],
            "total": len(tags),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@tags_bp.route("/<tag_id>", methods=["GET"])
def get_tag(tag_id):
    """Get a single tag by ID."""
    try:
        db = _get_db()
        with db.get_session() as session:
            doc = session.tags.find_one({"_id": ObjectId(tag_id)})

        if not doc:
            return jsonify({"error": f"Tag '{tag_id}' not found"}), 404

        return jsonify(_serialize_tag(doc))
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@tags_bp.route("/<tag_id>", methods=["PUT"])
def update_tag(tag_id):
    """Update a tag."""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Request body is required"}), 400

        now = datetime.now(timezone.utc)

        update_fields = {"updated_at": now}
        for field in ["tag_name", "category", "priority", "keywords", "description", "color", "active"]:
            if field in data:
                update_fields[field] = data[field]

        db = _get_db()
        with db.get_session() as session:
            result = session.tags.update_one(
                {"_id": ObjectId(tag_id)},
                {"$set": update_fields}
            )

        if result.matched_count == 0:
            return jsonify({"error": f"Tag '{tag_id}' not found"}), 404

        return jsonify({"message": f"Tag updated successfully"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@tags_bp.route("/", methods=["POST"])
def create_tag():
    """Create a new tag."""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Request body is required"}), 400

        tag_name = data.get("tag_name")
        if not tag_name:
            return jsonify({"error": "tag_name field is required"}), 400

        now = datetime.now(timezone.utc)

        doc = {
            "tag_name": tag_name,
            "category": data.get("category", "general"),
            "priority": data.get("priority", 0),
            "keywords": data.get("keywords", []),
            "description": data.get("description", ""),
            "color": data.get("color", "#6c757d"),
            "active": data.get("active", True),
            "created_at": now,
            "updated_at": now,
        }

        db = _get_db()
        with db.get_session() as session:
            result = session.tags.insert_one(doc)

        return jsonify({
            "message": f"Tag '{tag_name}' created successfully",
            "_id": str(result.inserted_id),
        }), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@tags_bp.route("/<tag_id>", methods=["DELETE"])
def delete_tag(tag_id):
    """Delete a tag."""
    try:
        db = _get_db()
        with db.get_session() as session:
            result = session.tags.delete_one({"_id": ObjectId(tag_id)})

        if result.deleted_count == 0:
            return jsonify({"error": f"Tag '{tag_id}' not found"}), 404

        return jsonify({"message": "Tag deleted successfully"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
