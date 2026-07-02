"""Correlation Orchestrator - Coordinates Q&A extraction and storage pipeline.

Generalized version that works with any BaseConnector implementation.
Replaces the Tidio-specific version that depended on TidioAPIClient.

Integrates with grace period system and concurrency controls.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional, Callable, Set, TYPE_CHECKING
from dataclasses import dataclass

from core.logging import log
from core.db.helpers import log_error_to_db
from core.utils.formatting import format_conversation
from .steps.step02_extraction.extraction import extract_conversation_pairs
from ..infrastructure.storage import save_conversation_pairs, _save_debug_payload
from .steps.step01_filtering.deduplication import filter_new_messages_only, save_last_processed_timestamp
from .steps.step09_enrichment.visitor_enrichment import VisitorEnrichment
from .steps.step11_profile.visitor_profile_manager import VisitorProfileManager
from ..infrastructure.progress_tracker import CorrelationProgress
from .step_tracker import CorrelationStepTracker

from .steps.step00_sync.conversation_sync import ConversationSync

if TYPE_CHECKING:
    from connectors.base import BaseConnector


@dataclass
class CorrelationContext:
    """Context for correlation execution.

    Contains all data needed for running correlation on a conversation.
    """
    visitor_id: str
    correlation_type: str  # 'bot_response' or 'transfer'
    all_messages: List[Dict[str, Any]]
    unprocessed_messages: List[str]
    response_text_clean: str
    hash_value: str

    # Optional metadata (enrichment)
    visitor_email: Optional[str] = None
    visitor_name: Optional[str] = None
    conversation_context: Optional[List[str]] = None
    transfer_info: Optional[Dict[str, Any]] = None
    timing_info: Optional[Dict[str, Any]] = None
    last_message_timestamp_from_api: float = 0.0


class CorrelationOrchestrator:
    """Orchestrates the correlation pipeline.

    Generalized version that accepts any BaseConnector instead of TidioAPIClient.

    Coordinates:
    - Message filtering and deduplication
    - Q&A pair extraction (time-window grouping)
    - Metadata enrichment (quality, topics, sentiment)
    - Storage to database

    Thread-safe with per-visitor locks and semaphores.
    """

    # RAM OPTIMIZATION: Add size caps to prevent unbounded dictionary growth
    MAX_VISITOR_LOCKS = 500

    def __init__(
        self,
        call_ai_api_func: Callable,
        operator_bot_id: int,
        operator_joyce_id: int = 0,
        operator_lola_id: int = 0,
        correlation_semaphore: asyncio.Semaphore = None,
        logged_pair_hashes: Set = None,
        correlation_tag_manager: Optional[Any] = None,
        prompt_text: Optional[str] = None,
        config: Optional[Any] = None,
        dedup_index: Optional[Any] = None,
        visitor_tracker: Optional[Any] = None,
        max_logged_pair_hashes: int = 10000,
        connector: Optional['BaseConnector'] = None
    ):
        """Initialize correlation orchestrator.

        Args:
            call_ai_api_func: Async function to call AI API
            operator_bot_id: Bot operator ID
            operator_joyce_id: Joyce operator ID (0 if not applicable)
            operator_lola_id: Lola operator ID (0 if not applicable)
            correlation_semaphore: Semaphore for concurrency control
            logged_pair_hashes: Set to track duplicates across correlations
            correlation_tag_manager: Optional CorrelationTagManager for BI tags
            prompt_text: Optional prompt text for evaluation
            config: Optional Config object for visitor enrichment
            dedup_index: Optional pre-loaded DeduplicationIndex
            visitor_tracker: Optional pre-loaded VisitorQuestionTracker
            max_logged_pair_hashes: Maximum size before LRU eviction
            connector: Optional BaseConnector for platform-specific operations
        """
        self.call_ai_api_func = call_ai_api_func
        self.operator_bot_id = operator_bot_id
        self.operator_joyce_id = operator_joyce_id
        self.operator_lola_id = operator_lola_id
        self.correlation_semaphore = correlation_semaphore or asyncio.Semaphore(2)
        self.logged_pair_hashes = logged_pair_hashes if logged_pair_hashes is not None else {}
        self.max_logged_pair_hashes = max_logged_pair_hashes
        self.correlation_tag_manager = correlation_tag_manager
        self.prompt_text = prompt_text
        self.config = config
        self.dedup_index = dedup_index
        self.visitor_tracker = visitor_tracker
        self.visitor_enrichment = None
        self.profile_manager = None
        self.connector = connector  # BaseConnector instead of TidioAPIClient

        # Step 0: Conversation sync
        self.conversation_sync = ConversationSync(
            operator_bot_id=operator_bot_id,
            operator_joyce_id=operator_joyce_id,
            operator_lola_id=operator_lola_id,
            config=config
        )

        # OPTIMIZATION: Cache visitor enrichment and profile manager
        if config and getattr(config, "visitor_enrichment", None) and getattr(config.visitor_enrichment, "enabled", False):
            try:
                self.visitor_enrichment = VisitorEnrichment(config)
                self.profile_manager = VisitorProfileManager()
            except Exception as exc:
                log.warning(
                    "Visitor enrichment initialization failed",
                    str(exc)
                )

        # Per-visitor locks for atomic operations
        self.visitor_locks: Dict[str, asyncio.Lock] = {}

    def _enforce_dict_cap(self, dictionary: Dict, max_size: int, dict_name: str) -> None:
        """Enforce size cap on dictionary using LRU eviction."""
        if len(dictionary) >= max_size:
            oldest_key = next(iter(dictionary))
            dictionary.pop(oldest_key, None)
            log.debug(
                f"[RAM] {dict_name} at capacity, evicted oldest entry",
                f"Remaining: {len(dictionary)} entries"
            )

    def _save_debug_messages(self, visitor_id: str, visitor_email: Optional[str], all_messages: List[Dict], filtered_messages: List[Dict]) -> None:
        """Save messages to JSON for debugging timestamp filtering."""
        if self.config and hasattr(self.config, 'correlation'):
            if not getattr(self.config.correlation, 'debug_mode', False):
                return

        try:
            debug_dir = Path(__file__).parent.parent.parent / "debug" / "correlation" / "step_01_messages"
            debug_dir.mkdir(parents=True, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            if visitor_email:
                email_prefix = visitor_email.split('@')[0]
            else:
                email_prefix = "unknown"

            debug_file = debug_dir / f"{email_prefix}_{timestamp}_messages.json"

            def extract_text(msg):
                msg_content = msg.get('message', {})
                if isinstance(msg_content, dict):
                    content_type = msg_content.get('type', '')
                    if content_type == 'text':
                        return msg_content.get('message', '')[:100]
                    elif content_type == 'url':
                        return f"[URL] {msg_content.get('url', '')}"[:100]
                    elif content_type == 'file':
                        return f"[FILE] {msg_content.get('name', '')}"[:100]
                    else:
                        return f"[{content_type}]"
                return msg.get('text', '')[:100]

            def extract_author(msg):
                msg_type = msg.get('type', '')
                if msg_type == 'message':
                    operator_id = msg.get('operator_id', 0)
                    if operator_id == 0 or not operator_id:
                        return 'visitor'
                    else:
                        return f'operator_{operator_id}'
                return msg_type

            debug_data = {
                "visitor_id": visitor_id,
                "debug_timestamp": timestamp,
                "total_messages_in_conversation": len(all_messages),
                "filtered_messages_count": len(filtered_messages),
                "summary": {
                    "messages_removed_by_filter": len(all_messages) - len(filtered_messages),
                    "first_filtered_message": {
                        "time": datetime.fromtimestamp(filtered_messages[0].get('time_sent', 0)).strftime("%Y-%m-%d %H:%M:%S") if filtered_messages else "N/A",
                        "author": extract_author(filtered_messages[0]) if filtered_messages else "N/A"
                    } if filtered_messages else None,
                    "last_filtered_message": {
                        "time": datetime.fromtimestamp(filtered_messages[-1].get('time_sent', 0)).strftime("%Y-%m-%d %H:%M:%S") if filtered_messages else "N/A",
                        "author": extract_author(filtered_messages[-1]) if filtered_messages else "N/A"
                    } if filtered_messages else None
                },
                "filtered_messages": [
                    {
                        "index": i,
                        "time_sent": msg.get('time_sent', 0),
                        "time_sent_readable": datetime.fromtimestamp(msg.get('time_sent', 0)).strftime("%Y-%m-%d %H:%M:%S") if msg.get('time_sent') else "N/A",
                        "author": extract_author(msg),
                        "text": extract_text(msg)[:80],
                        "msg_type": msg.get('type', 'unknown')
                    }
                    for i, msg in enumerate(filtered_messages)
                ]
            }

            max_retries = 5
            for attempt in range(1, max_retries + 1):
                try:
                    with open(debug_file, 'w', encoding='utf-8') as f:
                        json.dump(debug_data, f, indent=2, ensure_ascii=False)
                    log.correlation(
                        "[DEBUG] Message filtering debug saved",
                        f"File: {debug_file.name} | Total: {len(all_messages)} | Filtered: {len(filtered_messages)}",
                        visitor_id=visitor_id
                    )
                    break
                except Exception as write_error:
                    if attempt < max_retries:
                        import time
                        retry_delay = 2 ** (attempt - 1)
                        log.warning(
                            f"[DEBUG] Failed to save debug (attempt {attempt}/{max_retries})",
                            f"Error: {str(write_error)[:50]} | Retrying in {retry_delay}s...",
                            visitor_id=visitor_id
                        )
                        time.sleep(retry_delay)
                    else:
                        raise write_error
        except Exception as e:
            log.warning(f"Failed to save debug messages: {str(e)[:50]}", visitor_id=visitor_id)

    async def run_correlation(self, context: CorrelationContext) -> None:
        """Run correlation pipeline for a conversation."""
        tracker = CorrelationStepTracker(context.visitor_id, context.visitor_email)

        tracker.log(
            "START",
            "Correlation starting",
            f"Type: {context.correlation_type} | Visitor: {context.visitor_id[:12]}..."
        )

        # Step 0: Sync conversation via connector
        if self.connector:
            try:
                sync_success, synced_messages = await self.conversation_sync.sync_conversation(
                    visitor_id=context.visitor_id,
                    connector=self.connector,
                    visitor_email=context.visitor_email,
                    visitor_name=context.visitor_name,
                    tracker=tracker
                )

                if sync_success:
                    tracker.log(
                        "SYNC-COMPLETE",
                        "Step 0 complete",
                        f"Synced {len(synced_messages)} messages to conversations collection"
                    )
            except Exception as e:
                log.warning(
                    "[SYNC] Step 0 failed, continuing with correlation",
                    f"Error: {str(e)[:80]}",
                    visitor_id=context.visitor_id
                )
                log_error_to_db(
                    error_type="integration",
                    error_code="CONNECTOR_API_FAILED",
                    message=f"Step 0 conversation sync failed: {str(e)[:200]}",
                    component="correlation_orchestrator",
                    severity="warning",
                    visitor_id=context.visitor_id,
                    details={"step": "step00_sync", "error_type": type(e).__name__}
                )
        else:
            tracker.log(
                "SYNC-SKIP",
                "Step 0 skipped - no connector",
                "Conversation sync requires connector"
            )

        progress = CorrelationProgress(context.visitor_id, len(context.all_messages))

        async with self.correlation_semaphore:
            try:
                filtered_messages, latest_timestamp = await self._filter_and_reserve_messages(context, tracker)

                progress.log_filtering_complete(len(filtered_messages))

                self._save_debug_messages(context.visitor_id, context.visitor_email, context.all_messages, filtered_messages)

                if not filtered_messages:
                    tracker.log(
                        "FILTER",
                        "No new messages to correlate",
                        "All messages already processed"
                    )
                    return

                pairs = await self._extract_pairs(context, filtered_messages, progress, tracker)

                context.all_messages = []
                log.debug("Memory optimization", "Cleared context.all_messages after extraction", visitor_id=context.visitor_id)

                if not pairs:
                    tracker.log(
                        "EXTRACTION",
                        "No Q&A pairs extracted",
                        "Conversation may be spam or no clear questions"
                    )
                    progress.log_correlation_summary()
                    return

                total_saved = await self._save_pairs(context, pairs, filtered_messages, progress, tracker)

                if self.dedup_index:
                    self.dedup_index.save_if_dirty(visitor_id=context.visitor_id)

                if latest_timestamp > 0:
                    filtered_count = len(filtered_messages)
                    save_last_processed_timestamp(context.visitor_id, latest_timestamp, filtered_count)
                    tracker.log(
                        "TIMESTAMP-SAVED",
                        "Timestamp saved after successful correlation",
                        f"TS: {latest_timestamp} | Processed: {filtered_count} msgs"
                    )

                filtered_messages.clear()
                pairs.clear()
                log.debug("Memory optimization", "Cleared filtered_messages and pairs after save", visitor_id=context.visitor_id)

                tracker.log(
                    "COMPLETE",
                    "Visitor intelligence complete",
                    f"Processed messages"
                )

            except Exception as e:
                import traceback
                full_traceback = traceback.format_exc()

                log.error(
                    f"Correlation failed: {str(e)}",
                    f"Error type: {type(e).__name__} | Timestamp NOT saved",
                    visitor_id=context.visitor_id
                )

                log.debug(
                    "Correlation traceback",
                    full_traceback[:2000],
                    visitor_id=context.visitor_id
                )

                log_error_to_db(
                    error_type="processing",
                    error_code="CORRELATION_STEP_FAILED",
                    message=f"Correlation failed: {str(e)[:200]}",
                    component="correlation_orchestrator",
                    severity="error",
                    visitor_id=context.visitor_id,
                    details={
                        "correlation_type": context.correlation_type,
                        "error_type": type(e).__name__,
                        "error_message": str(e)[:500],
                        "traceback": full_traceback[:1000]
                    }
                )

            finally:
                import gc
                gc.collect()
                log.debug("Memory cleanup", "Garbage collection forced after correlation", visitor_id=context.visitor_id)

    async def _filter_and_reserve_messages(
        self,
        context: CorrelationContext,
        tracker: CorrelationStepTracker
    ) -> tuple[List[Dict[str, Any]], float]:
        """Filter new messages (timestamp saved at END of correlation)."""
        async with self._get_visitor_lock(context.visitor_id):
            tracker.log(
                "FILTER",
                "Filtering messages",
                f"Checking {len(context.all_messages)} total messages"
            )

            filtered_messages = filter_new_messages_only(
                context.all_messages,
                context.visitor_id,
                tracker=tracker
            )

            latest_timestamp = 0.0
            if filtered_messages:
                latest_timestamp = max(
                    msg.get('time_sent', 0) for msg in filtered_messages
                )

                tracker.log(
                    "FILTER-RESERVE",
                    "Messages ready for processing",
                    f"Processing {len(filtered_messages)} new messages | TS: {latest_timestamp}"
                )

            _save_debug_payload(
                step_name="step01_message_filtering",
                payload={
                    "visitor_id": context.visitor_id,
                    "timestamp": datetime.now().isoformat(),
                    "total_messages": len(context.all_messages),
                    "new_messages_count": len(filtered_messages),
                    "already_processed": len(context.all_messages) - len(filtered_messages),
                    "latest_timestamp": latest_timestamp
                },
                visitor_id=context.visitor_id,
                visitor_email=context.visitor_email,
                config=self.config
            )

            return filtered_messages, latest_timestamp

    async def _extract_pairs(
        self,
        context: CorrelationContext,
        filtered_messages: List[Dict[str, Any]],
        progress: Optional[CorrelationProgress] = None,
        tracker: Optional[CorrelationStepTracker] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """Extract Q&A pairs from filtered messages."""
        if self.config and hasattr(self.config, 'correlation'):
            if not self.config.correlation.steps.get('extraction', True):
                if tracker:
                    tracker.log("SKIPPED", "Extraction disabled in config", "Correlation will not extract Q&A pairs")
                else:
                    log.correlation("[SKIPPED] Extraction disabled in config", "Correlation will not extract Q&A pairs",
                                    visitor_id=context.visitor_id, email=context.visitor_email)
                return None

        if progress:
            progress.log_extraction_start()

        def format_conversation_func(msgs):
            return format_conversation(
                msgs, 0,
                self.operator_bot_id,
                self.operator_joyce_id,
                self.operator_lola_id,
                include_full_timestamp=True
            )

        latest_responder = "bot" if context.correlation_type == "bot_response" else "operator"

        pairs = await extract_conversation_pairs(
            call_ai_api_func=self.call_ai_api_func,
            format_conversation_func=format_conversation_func,
            visitor_id=context.visitor_id,
            all_messages=filtered_messages,
            latest_questions=context.unprocessed_messages,
            latest_answer=context.response_text_clean,
            latest_responder=latest_responder,
            operator_bot_id=self.operator_bot_id,
            operator_joyce_id=self.operator_joyce_id,
            operator_lola_id=self.operator_lola_id,
            tracker=tracker,
            visitor_email=context.visitor_email
        )

        if progress:
            progress.log_extraction_complete(len(pairs) if pairs else 0)

        if pairs:
            _save_debug_payload(
                step_name="step02_extraction",
                payload={
                    "visitor_id": context.visitor_id,
                    "extracted_pairs_count": len(pairs),
                    "pairs": [
                        {
                            "question": p.get('question', '')[:100],
                            "answer": p.get('answer', '')[:100],
                            "responder": p.get('responder'),
                            "confidence": p.get('confidence'),
                            "source": p.get('source', 'unknown')
                        }
                        for p in pairs[:5]
                    ]
                },
                visitor_id=context.visitor_id,
                visitor_email=context.visitor_email,
                config=self.config
            )

        if not pairs:
            fallback_question = " ".join(context.unprocessed_messages or []).strip()
            fallback_answer = (context.response_text_clean or "").strip()

            if filtered_messages:
                if tracker:
                    tracker.log("EXTRACTION", "No Q&A pairs found", f"{len(filtered_messages)} messages analyzed")
                else:
                    log.correlation("[EXTRACTION] No Q&A pairs found", f"{len(filtered_messages)} messages analyzed",
                                    visitor_id=context.visitor_id)

            if (
                context.correlation_type == "bot_response"
                and fallback_question
                and fallback_answer
                and any(ch.isalpha() for ch in fallback_question)
            ):
                if tracker:
                    tracker.log("EXTRACTION", "AI returned no pairs, generating fallback", f"Question: {fallback_question[:80]}...")
                else:
                    log.correlation("[EXTRACTION] AI returned no pairs, generating fallback", f"Question: {fallback_question[:80]}...",
                                    visitor_id=context.visitor_id)

                pairs = [{
                    "question": fallback_question,
                    "answer": fallback_answer,
                    "responder": "bot",
                    "confidence": 0.95,
                    "source": "fallback_direct_pair"
                }]

        return pairs

    async def _save_pairs(
        self,
        context: CorrelationContext,
        pairs: List[Dict[str, Any]],
        filtered_messages: List[Dict[str, Any]],
        progress: Optional[CorrelationProgress] = None,
        tracker: Optional[CorrelationStepTracker] = None
    ) -> int:
        """Save extracted pairs with enrichment."""
        transfer_info = None
        if context.correlation_type == "transfer":
            transfer_info = {
                'required': True,
                'reason': context.transfer_info.get('reason', 'Unknown') if context.transfer_info else 'Unknown',
                'operator': context.transfer_info.get('operator') if context.transfer_info else None
            }

        if tracker:
            tracker.log("SAVING", "Starting to save pairs", f"Saving {len(pairs)} extracted pairs to database")
        elif progress:
            log.correlation("[SAVING] Starting to save pairs", f"Saving {len(pairs)} extracted pairs to database",
                            visitor_id=context.visitor_id, email=context.visitor_email)

        total_saved = await save_conversation_pairs(
            visitor_id=context.visitor_id,
            pairs=pairs,
            logged_pair_hashes=self.logged_pair_hashes,
            call_ai_api_func=self.call_ai_api_func,
            prompt_text=self.prompt_text,
            visitor_email=context.visitor_email,
            visitor_name=context.visitor_name,
            conversation_context=context.conversation_context,
            transfer_info=transfer_info,
            timing_info=context.timing_info,
            conversation_messages=filtered_messages,
            conversation_id=context.visitor_id,
            correlation_tag_manager=self.correlation_tag_manager,
            config=self.config,
            visitor_enrichment=self.visitor_enrichment,
            dedup_index=self.dedup_index,
            visitor_tracker=self.visitor_tracker,
            profile_manager=self.profile_manager,
            tracker=tracker,
            last_message_timestamp_from_api=context.last_message_timestamp_from_api,
            max_logged_pair_hashes=self.max_logged_pair_hashes,
            connector=self.connector  # Pass connector for tag sync
        )

        if progress:
            tier_breakdown = {'ai_perfect': 0, 'support_perfect': 0}
            progress.log_saving_complete(total_saved, tier_breakdown)

        return total_saved

    def _get_visitor_lock(self, visitor_id: str) -> asyncio.Lock:
        """Get or create lock for visitor."""
        if visitor_id in self.visitor_locks:
            return self.visitor_locks[visitor_id]

        self._enforce_dict_cap(self.visitor_locks, self.MAX_VISITOR_LOCKS, "visitor_locks")

        lock = asyncio.Lock()
        self.visitor_locks[visitor_id] = lock
        return lock


__all__ = ["CorrelationOrchestrator", "CorrelationContext"]