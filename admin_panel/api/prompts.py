"""Prompt management API - CRUD for sources collection."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

prompts_bp = Blueprint("prompts", __name__)


def _get_db():
    """Get database instance."""
    from core.db.connection import get_database
    return get_database()


def _serialize_prompt(doc: dict) -> dict:
    """Serialize a prompt document for JSON response."""
    return {
        "_id": str(doc.get("_id", "")),
        "type": doc.get("type", ""),
        "content": doc.get("content", ""),
        "hash": doc.get("hash", ""),
        "size": len(doc.get("content", "")),
        "active": doc.get("active", True),
        "updated_at": doc.get("updated_at", "").isoformat() if isinstance(doc.get("updated_at"), datetime) else str(doc.get("updated_at", "")),
        "created_at": doc.get("created_at", "").isoformat() if isinstance(doc.get("created_at"), datetime) else str(doc.get("created_at", "")),
    }


@prompts_bp.route("/", methods=["GET"])
def list_prompts():
    """List all prompts (metadata only, no content)."""
    try:
        db = _get_db()
        with db.get_session() as session:
            prompts = list(session.sources.find(
                {},
                {"content": 0}  # Exclude content for list view
            ).sort("type", 1))

        result = []
        for doc in prompts:
            result.append({
                "_id": str(doc.get("_id", "")),
                "type": doc.get("type", ""),
                "hash": doc.get("hash", ""),
                "size": len(doc.get("content", "")) if "content" in doc else doc.get("size", 0),
                "active": doc.get("active", True),
                "updated_at": doc.get("updated_at", "").isoformat() if isinstance(doc.get("updated_at"), datetime) else str(doc.get("updated_at", "")),
            })

        return jsonify({"prompts": result, "total": len(result)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@prompts_bp.route("/<prompt_type>", methods=["GET"])
def get_prompt(prompt_type):
    """Get a single prompt by type."""
    try:
        db = _get_db()
        with db.get_session() as session:
            doc = session.sources.find_one({"type": prompt_type})

        if not doc:
            return jsonify({"error": f"Prompt type '{prompt_type}' not found"}), 404

        return jsonify(_serialize_prompt(doc))
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@prompts_bp.route("/<prompt_type>", methods=["PUT"])
def update_prompt(prompt_type):
    """Update a prompt's content."""
    try:
        data = request.get_json()
        if not data or "content" not in data:
            return jsonify({"error": "content field is required"}), 400

        content = data["content"]
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
        now = datetime.now(timezone.utc)

        db = _get_db()
        with db.get_session() as session:
            result = session.sources.update_one(
                {"type": prompt_type},
                {
                    "$set": {
                        "content": content,
                        "hash": content_hash,
                        "updated_at": now,
                    }
                },
                upsert=True
            )

        return jsonify({
            "message": f"Prompt '{prompt_type}' updated successfully",
            "hash": content_hash,
            "size": len(content),
            "upserted": result.upserted_id is not None,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@prompts_bp.route("/", methods=["POST"])
def create_prompt():
    """Create a new prompt."""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Request body is required"}), 400

        prompt_type = data.get("type")
        content = data.get("content", "")

        if not prompt_type:
            return jsonify({"error": "type field is required"}), 400

        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
        now = datetime.now(timezone.utc)

        db = _get_db()
        with db.get_session() as session:
            # Check if type already exists
            existing = session.sources.find_one({"type": prompt_type})
            if existing:
                return jsonify({"error": f"Prompt type '{prompt_type}' already exists"}), 409

            doc = {
                "type": prompt_type,
                "content": content,
                "hash": content_hash,
                "active": data.get("active", True),
                "created_at": now,
                "updated_at": now,
            }
            result = session.sources.insert_one(doc)

        return jsonify({
            "message": f"Prompt '{prompt_type}' created successfully",
            "_id": str(result.inserted_id),
            "hash": content_hash,
            "size": len(content),
        }), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@prompts_bp.route("/<prompt_type>", methods=["DELETE"])
def delete_prompt(prompt_type):
    """Delete a prompt by type."""
    try:
        db = _get_db()
        with db.get_session() as session:
            result = session.sources.delete_one({"type": prompt_type})

        if result.deleted_count == 0:
            return jsonify({"error": f"Prompt type '{prompt_type}' not found"}), 404

        return jsonify({"message": f"Prompt '{prompt_type}' deleted successfully"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
