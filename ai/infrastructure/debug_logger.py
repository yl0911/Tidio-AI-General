"""Correlation Debug Logger - Logs AI requests for correlation phases by user email."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any
import re

import aiofiles

from core.logging import log


# Step number mapping for correlation debug folders (consistent with bot.py)
PHASE_STEP_NUMBERS = {
    "captcha": "step_17a_captcha",
    "email": "step_14a_email",
    "target_urls": "step_18_target_urls",
}


class CorrelationDebugLogger:
    """Logger for correlation system AI requests, organized by phase and user email."""

    def __init__(self, debug_enabled: bool = True):
        """Initialize correlation debug logger.

        Args:
            debug_enabled: Whether to save debug logs (from config.debug.ai_payloads)
        """
        self.debug_enabled = debug_enabled

    def _sanitize_email(self, email: Optional[str]) -> str:
        """Sanitize email for use as folder name.

        Replaces special characters to create valid folder names.
        Examples:
            - "john@example.com" → "john@example.com"
            - "user+tag@domain.co.uk" → "user+tag@domain.co.uk"
            - Special chars like / \\ : * ? " < > | → _

        Args:
            email: Email address to sanitize, or None

        Returns:
            Sanitized email string, or "unknown" if email is None/empty
        """
        if not email or not isinstance(email, str):
            return "unknown"

        # Replace problematic filesystem characters
        # Keep @ and . and + as they're safe in filenames
        sanitized = re.sub(r'[<>:"/\\|?*]', '_', email.strip())

        return sanitized if sanitized else "unknown"

    async def save_correlation_request(
        self,
        phase_name: str,
        visitor_data: Dict[str, Any],
        payload: Dict[str, Any],
        visitor_id: Optional[str] = None,
    ) -> None:
        """Save correlation phase AI request to debug folder organized by email.

        Saves to: tidio/debug/correlation/{phase_name}/{email}/{timestamp}_request.json

        Args:
            phase_name: Correlation phase name (e.g., "email", "captcha", "target_urls")
            visitor_data: Visitor data dict containing email and other fields
            payload: The AI request payload being sent
            visitor_id: Optional visitor ID for logging
        """
        if not self.debug_enabled:
            return

        try:
            # Map phase name to numbered step folder (consistent with bot.py)
            numbered_phase = PHASE_STEP_NUMBERS.get(phase_name, f"step_99_{phase_name}")

            # Create directory structure: tidio/debug/correlation/{step_XX_phase}/
            # 4 parents from infrastructure/debug_logger.py to reach tidio/
            debug_dir = (
                Path(__file__).parent.parent.parent.parent
                / "debug"
                / "correlation"
                / numbered_phase
            )
            debug_dir.mkdir(parents=True, exist_ok=True)

            # Create filename with timestamp
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # Include milliseconds
            filename = f"{timestamp}_request.json"

            # Save payload to file
            file_path = debug_dir / filename

            # Prepare debug data - FULL payload for complete visibility
            messages = payload.get("messages", [])
            email = visitor_data.get("email") or visitor_data.get("visitor_email") or "unknown"

            debug_data = {
                "timestamp": timestamp,
                "visitor_id": visitor_id,
                "email": email,
                "phase": phase_name,
                "message_count": len(messages),
                "payload": payload  # FULL payload contains all message details already
            }

            # Write to file asynchronously (non-blocking)
            async with aiofiles.open(file_path, 'w', encoding='utf-8') as f:
                await f.write(json.dumps(debug_data, indent=2, ensure_ascii=False))

            log.debug(
                f"[CORRELATION] {phase_name} phase AI request saved",
                f"Email: {email} | File: {filename} | Messages: {len(messages)}",
                visitor_id=visitor_id
            )

        except Exception as e:
            # Don't let debug logging break the main flow
            log.debug(
                f"[CORRELATION] Failed to save {phase_name} debug request: {str(e)[:50]}",
                "",
                visitor_id=visitor_id
            )


__all__ = ["CorrelationDebugLogger"]
