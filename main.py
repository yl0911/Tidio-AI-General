#!/usr/bin/env python3
"""
AI Bot General - Unified Entry Point
=====================================

A generalized, pluggable AI customer service bot that supports:
- Multiple LLM providers (OpenAI, Anthropic, Gemini, DeepSeek, Ollama, etc.)
- Pluggable platform connectors (Tidio, Demo, custom)
- Local MongoDB for data storage
- Web-based admin panel for configuration and data management

Usage:
  python main.py              Start the bot with admin panel
  python main.py --bot-only   Start only the bot (no admin panel)
  python main.py --admin-only Start only the admin panel
  python main.py --help       Show help
"""

from __future__ import annotations

import argparse
import asyncio
import signal
import sys
import threading
import time
from pathlib import Path

# Windows console encoding
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AI Bot General - Pluggable AI Customer Service Bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", "-c", default="config.yaml",
                        help="Path to configuration file (default: config.yaml)")
    parser.add_argument("--bot-only", action="store_true",
                        help="Start only the bot (no admin panel)")
    parser.add_argument("--admin-only", action="store_true",
                        help="Start only the admin panel (no bot)")
    parser.add_argument("--admin-port", type=int, default=None,
                        help="Override admin panel port")
    return parser.parse_args()


def run_admin_panel(config, port_override: int = None):
    """Run the Flask admin panel in a separate thread."""
    try:
        from admin_panel.app import create_app

        config_path = str(config._config_path) if hasattr(config, '_config_path') else "config.yaml"
        app = create_app(config_path=config_path, standalone=True)

        if port_override:
            port = port_override
        elif hasattr(config, 'admin_panel'):
            admin_cfg = config.admin_panel
            port = admin_cfg.get('port', 5000) if isinstance(admin_cfg, dict) else getattr(admin_cfg, 'port', 5000)
        else:
            port = 5000

        host = "0.0.0.0"
        if hasattr(config, 'admin_panel'):
            admin_cfg = config.admin_panel
            host = admin_cfg.get('host', '0.0.0.0') if isinstance(admin_cfg, dict) else getattr(admin_cfg, 'host', '0.0.0.0')

        print(f"\n{'='*60}")
        print(f"  Admin Panel: http://localhost:{port}")
        print(f"{'='*60}\n")

        app.run(host=host, port=port, debug=False, use_reloader=False)
    except Exception as e:
        print(f"\n[ERROR] Admin panel failed to start: {e}")
        import traceback
        traceback.print_exc()


async def run_bot(config, logger=None):
    """Run the bot with configured connector."""
    from core.logging import log
    from orchestrator.bot import BotOrchestrator

    # Logger should already be initialized by main()
    if logger is None:
        from core.logging import setup_logging, set_logger
        logger = setup_logging(config)
        set_logger(logger)

    # Get display values
    connector_name = "unknown"
    if hasattr(config, 'connector'):
        conn = config.connector
        connector_name = conn.get('name', 'demo') if isinstance(conn, dict) else getattr(conn, 'name', 'demo')

    llm_provider = "unknown"
    llm_model = ""
    if hasattr(config, 'llm'):
        llm = config.llm
        llm_provider = llm.get('provider', 'openai') if isinstance(llm, dict) else getattr(llm, 'provider', 'openai')
        llm_cfg = llm.get('config', {}) if isinstance(llm, dict) else {}
        llm_model = llm_cfg.get('model', '') if isinstance(llm_cfg, dict) else getattr(llm_cfg, 'model', '')

    db_name = "ai_bot"
    if hasattr(config, 'database'):
        db = config.database
        db_name = db.get('database_name', 'ai_bot') if isinstance(db, dict) else getattr(db, 'database_name', 'ai_bot')

    print(f"""
{'='*60}
  AI Bot General - Customer Service Engine
{'='*60}
  Connector : {connector_name}
  LLM       : {llm_provider} ({llm_model})
  Database  : MongoDB ({db_name})
{'='*60}
    """)

    bot = BotOrchestrator(config, logger)

    loop = asyncio.get_event_loop()

    def signal_handler():
        print("\n[Shutdown] Received interrupt signal...")
        bot.stop()

    try:
        loop.add_signal_handler(signal.SIGINT, signal_handler)
        loop.add_signal_handler(signal.SIGTERM, signal_handler)
    except (NotImplementedError, OSError):
        pass

    await bot.run()


def main():
    args = parse_args()

    from core.config import load_config
    from core.logging import setup_logging, set_logger
    config = load_config(args.config)

    # Initialize logger FIRST — before anything else needs it
    logger = setup_logging(config)
    set_logger(logger)

    run_bot_flag = not args.admin_only
    run_admin_flag = not args.bot_only

    # Check if admin panel is enabled
    if run_admin_flag and hasattr(config, 'admin_panel'):
        admin_cfg = config.admin_panel
        if isinstance(admin_cfg, dict) and not admin_cfg.get('enabled', True):
            run_admin_flag = False

    if run_admin_flag:
        # Compute admin port for URL display before starting thread
        _admin_port = 5000
        if args.admin_port:
            _admin_port = args.admin_port
        elif hasattr(config, 'admin_panel'):
            admin_cfg = config.admin_panel
            _admin_port = admin_cfg.get('port', 5000) if isinstance(admin_cfg, dict) else getattr(admin_cfg, 'port', 5000)

        print(f"\n{'='*60}")
        print(f"  Admin Panel: http://localhost:{_admin_port}")
        print(f"{'='*60}\n")

        admin_thread = threading.Thread(
            target=run_admin_panel,
            args=(config,),
            kwargs={"port_override": args.admin_port},
            daemon=True,
        )
        admin_thread.start()

        # Give Flask time to bind the port before continuing
        time.sleep(2)

    if run_bot_flag:
        try:
            asyncio.run(run_bot(config, logger))
        except KeyboardInterrupt:
            print("\n[Shutdown] Bot stopped by user")
    elif run_admin_flag:
        print("Admin panel running. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n[Shutdown] Admin panel stopped")
    else:
        print("Error: No components to run. Check your configuration.")
        sys.exit(1)


if __name__ == "__main__":
    main()
