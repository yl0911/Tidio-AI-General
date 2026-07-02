"""Progress tracking for correlation extraction pipeline.

Tracks progress through each phase of correlation:
- Filtering new messages
- Extracting Q&A pairs
- Deduplication
- Quality assessment
- Saving to database
"""

from __future__ import annotations

from typing import Dict, Any
from datetime import datetime
from core.logging import log


class CorrelationProgress:
    """Track correlation extraction progress."""

    def __init__(self, visitor_id: str, total_messages: int):
        """Initialize progress tracker.

        Args:
            visitor_id: Visitor ID
            total_messages: Total messages fetched from API (before filtering)
        """
        self.visitor_id = visitor_id
        self.total_fetched = total_messages  # Total from API (before timestamp filter)
        self.total_messages = total_messages  # Keep for backwards compatibility
        self.start_time = datetime.now()

        self.messages_filtered = 0
        self.pairs_extracted = 0
        self.pairs_after_dedup = 0
        self.pairs_saved = 0
        self.current_phase = "starting"

        # Track where pairs are saved (by table)
        self.tier_breakdown: Dict[str, int] = {}

    def log_filtering_complete(self, filtered_count: int) -> None:
        """Log filtering phase completion.

        Args:
            filtered_count: Number of messages after filtering
        """
        self.messages_filtered = filtered_count
        removed = self.total_messages - filtered_count
        pct = int((filtered_count / self.total_messages * 100)) if self.total_messages > 0 else 0

        log.correlation(
            "[FILTERING] Messages after timestamp filter",
            f"{filtered_count}/{self.total_messages} messages ({pct}% retained, {removed} removed)",
            visitor_id=self.visitor_id
        )

    def log_extraction_start(self) -> None:
        """Log extraction starting."""
        log.correlation(
            "[EXTRACTION] Starting Q&A pair extraction",
            f"Analyzing {self.messages_filtered} messages",
            visitor_id=self.visitor_id
        )

    def log_extraction_complete(self, pair_count: int) -> None:
        """Log extraction phase completion.

        Args:
            pair_count: Number of Q&A pairs extracted
        """
        self.pairs_extracted = pair_count

        if pair_count == 0:
            log.correlation(
                "[EXTRACTION] No Q&A pairs extracted",
                f"Analyzed {self.messages_filtered} messages, 0 pairs found",
                visitor_id=self.visitor_id
            )
        else:
            pairs_per_msg = self.messages_filtered / pair_count if pair_count > 0 else 0
            log.correlation(
                "[EXTRACTION] Q&A pairs extracted",
                f"{pair_count} pairs from {self.messages_filtered} messages ({pairs_per_msg:.1f} msgs/pair)",
                visitor_id=self.visitor_id
            )

    def log_saving_complete(self, total_saved: int, tier_breakdown: Dict[str, int]) -> None:
        """Log saving phase completion.

        Args:
            total_saved: Total pairs saved
            tier_breakdown: Dict of tier -> count
        """
        self.pairs_saved = total_saved
        self.tier_breakdown = tier_breakdown

        breakdown_str = ", ".join(
            f"{tier}:{count}"
            for tier, count in tier_breakdown.items()
            if count > 0
        )

        if total_saved == 0:
            log.correlation(
                "[SAVING] No pairs saved",
                "All pairs filtered or duplicates",
                visitor_id=self.visitor_id
            )
        else:
            log.correlation(
                "[SAVING] Pairs saved to database",
                f"{total_saved} total pairs ({breakdown_str})",
                visitor_id=self.visitor_id
            )

    def log_correlation_summary(self) -> None:
        """Log final correlation summary."""
        elapsed = (datetime.now() - self.start_time).total_seconds()

        log.correlation(
            "[SUMMARY] Correlation complete",
            f"Extracted {self.pairs_extracted} pairs in {elapsed:.1f}s",
            visitor_id=self.visitor_id
        )
