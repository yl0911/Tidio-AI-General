"""Admin Panel - Flask application factory."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Optional

from flask import Flask, render_template, jsonify
from flask_cors import CORS


def create_app(config_path: str = "config.yaml", standalone: bool = False) -> Flask:
    """Create and configure the Flask admin panel application.

    Args:
        config_path: Path to config.yaml
        standalone: If True, initialize its own DB connection
    """
    app = Flask(
        __name__,
        template_folder=str(Path(__file__).parent / "templates"),
        static_folder=str(Path(__file__).parent / "static"),
    )
    app.config["SECRET_KEY"] = "dev-key-change-in-production"

    CORS(app)

    # Initialize database if standalone mode
    if standalone:
        from core.config import load_config
        from core.db.connection import init_database
        config = load_config(config_path)
        init_database(config)

    # Register API blueprints
    from .api.prompts import prompts_bp
    from .api.tags import tags_bp
    from .api.conversations import conversations_bp
    from .api.visitors import visitors_bp
    from .api.analytics import analytics_bp
    from .api.errors import errors_bp
    from .api.config_routes import config_bp
    from .api.chat import chat_bp

    app.register_blueprint(prompts_bp, url_prefix="/api/prompts")
    app.register_blueprint(tags_bp, url_prefix="/api/tags")
    app.register_blueprint(conversations_bp, url_prefix="/api/conversations")
    app.register_blueprint(visitors_bp, url_prefix="/api/visitors")
    app.register_blueprint(analytics_bp, url_prefix="/api/analytics")
    app.register_blueprint(errors_bp, url_prefix="/api/errors")
    app.register_blueprint(config_bp, url_prefix="/api/config")
    app.register_blueprint(chat_bp)

    # Page routes
    @app.route("/")
    def dashboard():
        return render_template("dashboard.html")

    @app.route("/chat")
    def chat_page():
        return render_template("chat.html")

    @app.route("/prompts")
    def prompts_page():
        return render_template("prompts/list.html")

    @app.route("/prompts/<prompt_type>")
    def prompt_edit_page(prompt_type):
        return render_template("prompts/edit.html", prompt_type=prompt_type)

    @app.route("/tags")
    def tags_page():
        return render_template("tags/list.html")

    @app.route("/conversations")
    def conversations_page():
        return render_template("conversations/list.html")

    @app.route("/conversations/<conv_id>")
    def conversation_detail_page(conv_id):
        return render_template("conversations/detail.html", conv_id=conv_id)

    @app.route("/visitors")
    def visitors_page():
        return render_template("visitors/list.html")

    @app.route("/analytics")
    def analytics_page():
        return render_template("analytics/overview.html")

    @app.route("/settings")
    def settings_page():
        return render_template("settings/index.html")

    @app.route("/api/health")
    def health():
        return jsonify({"status": "ok", "service": "admin_panel"})

    return app
