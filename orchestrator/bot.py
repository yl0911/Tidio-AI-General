"""Generalized Bot Orchestrator.

Platform-agnostic orchestrator that works with any BaseConnector implementation.
Replaces the Tidio-specific TidioBotOrchestrator.
"""
from __future__ import annotations

import asyncio
import signal
import sys
import time
from datetime import datetime
from typing import Any, Dict, Optional

from core.config import Config, load_config
from core.logging import TidioLogger, setup_logging, set_logger, log
from core.db.connection import init_database
from ai.client import AIClient
from connectors.base import BaseConnector, BaseMessage, BaseEventHandler, BaseSession, MessageRole
from connectors.registry import ConnectorRegistry


class BotOrchestrator:
    """Main bot orchestrator that works with any platform connector.

    Responsibilities:
    - Initialize database, AI client, and connector
    - Run the main message processing loop
    - Coordinate between connector events and AI processing
    - Manage graceful shutdown
    """

    def __init__(self, config: Config, logger: TidioLogger):
        self.config = config
        self.logger = logger
        self.ai_client: Optional[AIClient] = None
        self.connector: Optional[BaseConnector] = None
        self._running = False
        self._shutdown_event = asyncio.Event()

        # Concurrency controls
        max_bot = config.concurrency.max_bot_processing
        max_corr = config.concurrency.max_correlation_processing
        self.bot_semaphore = asyncio.Semaphore(max_bot)
        self.correlation_semaphore = asyncio.Semaphore(max_corr)

        # State tracking
        self.visitor_processing_locks: Dict[str, asyncio.Lock] = {}
        self.prompt_text: str = ""
        self._max_visitor_locks = config.memory_management.get("max_visitor_locks", 500)

    async def initialize(self) -> None:
        """Initialize all components."""
        log.system("Initializing", "Bot Orchestrator starting...")

        # 1. Initialize database
        init_database(self.config)
        log.system("Database", "MongoDB connection initialized")

        # 2. Initialize AI client
        self.ai_client = AIClient(self.config)
        await self.ai_client.initialize()
        provider_name = (
            self.config.llm.get("provider", "openai")
            if isinstance(self.config.llm, dict)
            else getattr(self.config.llm, "provider", "openai")
        )
        log.system("AI Client", f"Initialized with provider: {provider_name}")

        # 3. Initialize connector
        connector_name = (
            self.config.connector.get("name", "demo")
            if isinstance(self.config.connector, dict)
            else getattr(self.config.connector, "name", "demo")
        )
        connector_config = (
            self.config.connector.get("config", {})
            if isinstance(self.config.connector, dict)
            else getattr(self.config.connector, "config", {})
        )

        # Discover available connectors
        registry = ConnectorRegistry()
        registry.discover()

        # Create connector instance
        self.connector = registry.create(connector_name, connector_config)
        log.system("Connector", f"Loaded connector: {connector_name}")

        # 4. Load prompt
        await self._load_prompt()

        log.system("Initialized", "All components ready")

    async def _load_prompt(self) -> None:
        """Load the main bot prompt from file or MongoDB."""
        prompt_path = self._find_prompt_file()
        if prompt_path and prompt_path.exists():
            try:
                self.prompt_text = prompt_path.read_text(encoding="utf-8")
                log.system("Prompt", f"Loaded from {prompt_path.name} ({len(self.prompt_text)} chars)")
            except Exception as e:
                log.warning("Prompt", f"Failed to load: {e}")
                self.prompt_text = "You are a helpful customer service assistant."
        else:
            self.prompt_text = "You are a helpful customer service assistant."

    def _find_prompt_file(self):
        """Find the main prompt file."""
        from pathlib import Path
        candidates = [
            Path(__file__).parent.parent / "ai" / "bot" / "prompts" / "prompt.md",
        ]
        for p in candidates:
            if p.exists():
                return p
        return None

    async def run(self) -> None:
        """Main entry point: initialize and run the bot."""
        await self.initialize()

        # Setup signal handlers for graceful shutdown
        self._running = True

        log.system("Starting", "Bot is now running. Press Ctrl+C to stop.")

        try:
            # Connect to platform
            await self.connector.connect()
            await self.connector.on_startup()
            log.system("Connected", f"Connector {self.connector.__class__.__name__} connected")

            # Main message processing loop
            await self._message_loop()

        except asyncio.CancelledError:
            log.system("Shutdown", "Received cancellation signal")
        except Exception as e:
            log.error("Fatal Error", str(e))
        finally:
            await self.shutdown()

    async def _message_loop(self) -> None:
        """Main loop: receive messages and process them."""
        async for message in self.connector.receive_messages():
            if not self._running:
                break

            try:
                # Skip non-visitor messages
                if message.role != MessageRole.VISITOR:
                    continue

                # Process message with concurrency control
                asyncio.create_task(self._process_message(message))

            except Exception as e:
                log.error("Message Loop", f"Error: {e}")
                await asyncio.sleep(1)

    async def _process_message(self, message: BaseMessage) -> None:
        """Process a single visitor message through the AI pipeline."""
        visitor_id = message.visitor_id

        # Get or create per-visitor lock
        if visitor_id not in self.visitor_processing_locks:
            if len(self.visitor_processing_locks) >= self._max_visitor_locks:
                # Evict oldest lock
                oldest_key = next(iter(self.visitor_processing_locks))
                del self.visitor_processing_locks[oldest_key]
            self.visitor_processing_locks[visitor_id] = asyncio.Lock()

        lock = self.visitor_processing_locks[visitor_id]

        async with self.bot_semaphore:
            async with lock:
                try:
                    await self._analyze_and_respond(message)
                except Exception as e:
                    log.error("Processing", f"Error for {visitor_id}: {e}")

    async def _analyze_and_respond(self, message: BaseMessage) -> None:
        """Analyze message with AI and send response."""
        visitor_id = message.visitor_id

        # Show typing indicator
        await self.connector.send_typing_indicator(visitor_id, True)

        # Fetch conversation context
        session = await self.connector.fetch_conversation(visitor_id)

        # Build messages for AI
        messages = []
        if session:
            for m in session.messages[-20:]:  # Last 20 messages
                role = "user" if m.role == MessageRole.VISITOR else "assistant"
                messages.append({"role": role, "content": m.text})

        # Add current message if not already in context
        if not messages or messages[-1]["content"] != message.text:
            messages.append({"role": "user", "content": message.text})

        # Call AI
        response_text = await self.ai_client.call_chat_completion(
            messages=messages,
            instructions=self.prompt_text,
        )

        # Stop typing
        await self.connector.send_typing_indicator(visitor_id, False)

        # Send response
        if response_text:
            success = await self.connector.send_message(visitor_id, response_text)
            if success:
                log.message_out(visitor_id, response_text[:80])
            else:
                log.error("Send", f"Failed to send response to {visitor_id}")
        else:
            log.warning("AI", f"No response generated for {visitor_id}")

    async def shutdown(self) -> None:
        """Graceful shutdown."""
        self._running = False
        log.system("Shutdown", "Stopping bot...")

        if self.connector:
            try:
                await self.connector.on_shutdown()
                await self.connector.disconnect()
            except Exception as e:
                log.error("Shutdown", f"Connector disconnect error: {e}")

        if self.ai_client:
            try:
                await self.ai_client.close()
            except Exception as e:
                log.error("Shutdown", f"AI client close error: {e}")

        log.system("Shutdown", "Bot stopped successfully")

    def stop(self) -> None:
        """Signal the bot to stop."""
        self._running = False
        self._shutdown_event.set()