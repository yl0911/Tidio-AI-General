"""System configuration API (sanitized, no API keys)."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

config_bp = Blueprint("config", __name__)


def _get_db():
    """Get database instance."""
    from core.db.connection import get_database
    return get_database()


def _sanitize_config(config_obj) -> dict:
    """Build a sanitized config dict with no API keys or secrets.

    Config attributes are dicts, so we use .get() instead of dot-access.
    Each section is wrapped in try/except so one bad key won't crash the
    whole response.
    """
    result = {}

    # Database info
    try:
        db_section = getattr(config_obj, "database", {}) or {}
        result["database"] = {
            "uri": "***",  # Never expose connection string
            "database_name": db_section.get("database_name", "ai_bot"),
        }
    except Exception:
        result["database"] = {"uri": "***", "database_name": "ai_bot"}

    # LLM provider (no API key)
    try:
        llm = getattr(config_obj, "llm", None)
        if llm is not None:
            if not isinstance(llm, dict):
                llm = vars(llm) if hasattr(llm, "__dict__") else {}
            result["llm"] = {
                "provider": llm.get("provider", ""),
                "model": llm.get("model", ""),
                "base_url": llm.get("base_url", ""),
                "temperature": llm.get("temperature", 0),
                "max_tokens": llm.get("max_tokens", 0),
                "timeout_seconds": llm.get("timeout_seconds", 0),
            }
    except Exception:
        pass

    # Embeddings provider (no API key)
    try:
        emb = getattr(config_obj, "embeddings", None)
        if emb is not None:
            if not isinstance(emb, dict):
                emb = vars(emb) if hasattr(emb, "__dict__") else {}
            result["embeddings"] = {
                "provider": emb.get("provider", ""),
                "model": emb.get("model", ""),
                "dimensions": emb.get("dimensions", 0),
            }
    except Exception:
        pass

    # Connector
    try:
        conn = getattr(config_obj, "connector", None)
        if conn is not None:
            if not isinstance(conn, dict):
                conn = vars(conn) if hasattr(conn, "__dict__") else {}
            result["connector"] = {
                "name": conn.get("name", ""),
            }
    except Exception:
        pass

    # Admin panel
    try:
        ap = getattr(config_obj, "admin_panel", None)
        if ap is not None:
            if not isinstance(ap, dict):
                ap = vars(ap) if hasattr(ap, "__dict__") else {}
            result["admin_panel"] = {
                "enabled": ap.get("enabled", False),
                "host": ap.get("host", ""),
                "port": ap.get("port", 0),
            }
    except Exception:
        pass

    # Messaging
    try:
        msg = getattr(config_obj, "messaging", None)
        if msg is not None:
            if not isinstance(msg, dict):
                msg = vars(msg) if hasattr(msg, "__dict__") else {}
            result["messaging"] = {
                "delay_seconds": msg.get("delay_seconds", 0),
                "batch_enabled": msg.get("batch_enabled", False),
                "typing_indicator": msg.get("typing_indicator", False),
                "max_batch_size": msg.get("max_batch_size", 0),
            }
    except Exception:
        pass

    # Grace period
    try:
        gp = getattr(config_obj, "grace_period", None)
        if gp is not None:
            if not isinstance(gp, dict):
                gp = vars(gp) if hasattr(gp, "__dict__") else {}
            result["grace_period"] = {
                "enabled": gp.get("enabled", False),
                "operator_duration_minutes": gp.get("operator_duration_minutes", 0),
                "cleanup_after_hours": gp.get("cleanup_after_hours", 0),
            }
    except Exception:
        pass

    # Business hours
    try:
        bh = getattr(config_obj, "business_hours", None)
        if bh is not None:
            result["business_hours"] = bh
    except Exception:
        pass

    # Prompt management
    try:
        prompt = getattr(config_obj, "prompt", None)
        if prompt is not None:
            result["prompt"] = prompt
    except Exception:
        pass

    # Concurrency
    try:
        conc = getattr(config_obj, "concurrency", None)
        if conc is not None:
            if not isinstance(conc, dict):
                conc = vars(conc) if hasattr(conc, "__dict__") else {}
            result["concurrency"] = {
                "max_bot_processing": conc.get("max_bot_processing", 0),
                "max_correlation_processing": conc.get("max_correlation_processing", 0),
            }
    except Exception:
        pass

    return result


@config_bp.route("/", methods=["GET"])
def get_config():
    """Get current configuration (sanitized, no API keys)."""
    try:
        from core.config import load_config
        config = load_config()
        return jsonify(_sanitize_config(config))
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@config_bp.route("/", methods=["PUT"])
def update_config():
    """Update config values (writes to config.yaml).

    Note: This is a simplified implementation. In production,
    consider using a proper config management system.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Request body is required"}), 400

        # For now, return a message that config updates require file editing
        return jsonify({
            "message": "Configuration updates should be made by editing config.yaml directly.",
            "note": "Restart the service after making changes.",
            "requested_changes": list(data.keys()),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@config_bp.route("/db-stats", methods=["GET"])
def db_stats():
    """Get database collection statistics."""
    try:
        db = _get_db()
        stats = db.get_stats()
        return jsonify(stats)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
