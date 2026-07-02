"""
Correlation Step Tracker

Provides sequential step numbering for correlation logs.
Auto-increments step counter and passes visitor context.
"""

from typing import Optional
from core.logging import log


class CorrelationStepTracker:
    """
    Tracks and auto-increments correlation step numbers.

    Ensures sequential numbering starting from #0 for all correlation logs.
    Automatically passes visitor_id and email to logging calls.

    Usage:
        tracker = CorrelationStepTracker(visitor_id, email)
        tracker.log("START", "Correlation starting")  # [#0 - START]
        tracker.log("FILTER", "Filtering messages")   # [#1 - FILTER]
    """

    def __init__(self, visitor_id: str, email: Optional[str] = None):
        """
        Initialize step tracker.

        Args:
            visitor_id: Visitor ID for logging context
            email: Visitor email (optional, can be set later)
        """
        self.visitor_id = visitor_id
        self.email = email
        self.step = 0  # Start from #0

    def set_email(self, email: str):
        """
        Set or update email after initialization.

        Useful when email is fetched during correlation (e.g., at ENRICHMENT step).

        Args:
            email: Visitor email address
        """
        self.email = email

    def next(self, name: str) -> str:
        """
        Get next step number formatted as '[#N - NAME]'.

        Auto-increments internal step counter.

        Args:
            name: Step name (e.g., 'START', 'FILTER', 'EXTRACTION')

        Returns:
            Formatted step string: '[#0 - START]', '[#1 - FILTER]', etc.

        Example:
            >>> tracker = CorrelationStepTracker('abc123')
            >>> tracker.next('START')
            '[#0 - START]'
            >>> tracker.next('FILTER')
            '[#1 - FILTER]'
        """
        result = f"[#{self.step} - {name}]"
        self.step += 1
        return result

    def log(self, step_name: str, primary: str, secondary: str = None):
        """
        Log correlation message with auto-incremented step number.

        Automatically formats step number and passes visitor context.

        Args:
            step_name: Step name (e.g., 'START', 'FILTER')
            primary: Primary log message
            secondary: Secondary log message (optional details)

        Example:
            tracker.log("START", "Correlation starting", "Type: bot_response")
            # Logs: [CORRELATION] [abc123] [email@test.com] [#0 - START] Correlation starting -> Type: bot_response
        """
        step_label = self.next(step_name)
        log.correlation(
            f"{step_label} {primary}",
            secondary,
            visitor_id=self.visitor_id,
            email=self.email
        )
