"""Storage functions for saving Q&A pairs to SQLite database.

Enhanced with visitor enrichment and profile management.
"""

from __future__ import annotations

import asyncio
import json
import os
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Callable, Any

from core.logging import log
from ..correlation.steps.step06_deduplication.hybrid_deduplication import DeduplicationIndex, check_duplicate_hybrid, VisitorQuestionTracker
from ..correlation.steps.step05_metadata.metadata import extract_all_metadata_batched
from ..correlation.steps.step08_tagging.correlation_tag_manager import CorrelationTagManager
from ..correlation.steps.step09_enrichment.visitor_enrichment import VisitorEnrichment
from ..correlation.steps.step10_intelligence.visitor_intelligence import VisitorIntelligence
from ..correlation.steps.step11_profile.visitor_profile_manager import VisitorProfileManager
from core.db.helpers import (
    upsert_visitor_data_enhanced,
    save_correlation_run_timestamp,
    upsert_conversation
)
# NOTE: TidioTagSync removed - tag syncing is now handled via connector.sync_tags()
# Pass a connector parameter to save_conversation_pairs for platform-specific tag sync


def _save_debug_payload(step_name: str, payload: Dict, visitor_id: str, visitor_email: Optional[str] = None, config: Optional[Any] = None) -> None:
    """Save debug payload to step-specific directory with granular control.

    Args:
        step_name: Name of the correlation step (e.g., 'step01_extraction', 'step02_deduplication')
        payload: Data to save as JSON
        visitor_id: Visitor ID for file naming
        visitor_email: Visitor email for file naming prefix
        config: Configuration object (checks debug_mode and debug_steps)

    Debug folder structure:
        tidio/debug/correlation/
        ├── step01_extraction/
        ├── step02_deduplication/
        ├── step03_quality_assessment/
        └── ... (one folder per step)
    """
    try:
        # Check if debug mode is enabled
        debug_enabled = False
        debug_payload_path = None  # Will be computed relative to tidio module
        debug_steps = {}

        if config and hasattr(config, 'correlation'):
            debug_enabled = getattr(config.correlation, 'debug_mode', False)
            debug_payload_path = getattr(config.correlation, 'debug_payload_path', None)
            debug_steps = getattr(config.correlation, 'debug_steps', {})
        elif config and hasattr(config, 'debug_mode'):
            debug_enabled = config.debug_mode
            debug_payload_path = getattr(config, 'debug_payload_path', None)
            debug_steps = getattr(config, 'debug_steps', {})
        else:
            # Default: check if DEBUG environment variable is set
            debug_enabled = os.environ.get('DEBUG', '').lower() in ('true', '1', 'yes')

        if not debug_enabled:
            return

        # Check if this specific step's debug is enabled
        # Extract step key from step_name (e.g., "step01_extraction" -> "extraction")
        if "_" in step_name and step_name.startswith("step"):
            step_key = "_".join(step_name.split("_")[1:])  # Everything after "stepNN_"
        else:
            step_key = step_name

        # If debug_steps is configured, check if this step is enabled
        if debug_steps and step_key not in debug_steps:
            # Step not in debug_steps config, check if it should be enabled by default
            if not any(debug_steps.values()):  # Empty dict, enable all
                pass
            else:
                return  # Step explicitly disabled
        elif debug_steps and not debug_steps.get(step_key, True):
            # Step explicitly disabled in config
            return

        # Create step-specific directory
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # milliseconds

        # Extract email prefix (part before @) or use "unknown"
        if visitor_email:
            email_prefix = visitor_email.split('@')[0]
        else:
            email_prefix = "unknown"

        # Organize by step-specific folder
        if debug_payload_path is None:
            # Default to tidio/debug/correlation (4 parents from infrastructure/storage.py)
            debug_base_path = Path(__file__).parent.parent.parent.parent / "debug" / "correlation"
        else:
            debug_base_path = Path(debug_payload_path)
        step_debug_dir = debug_base_path / step_name
        step_debug_dir.mkdir(parents=True, exist_ok=True)

        # Save payload with email_timestamp_stepName format (with retry logic)
        debug_file = step_debug_dir / f"{email_prefix}_{timestamp}_{step_name}.json"

        max_retries = 5
        for attempt in range(1, max_retries + 1):
            try:
                with open(debug_file, 'w', encoding='utf-8') as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)

                log.debug(
                    f"[DEBUG] Saved {step_name} payload",
                    f"File: tidio/debug/{step_name}/{debug_file.name}",
                    visitor_id=visitor_id
                )
                break  # Success, exit retry loop
            except Exception as write_error:
                if attempt < max_retries:
                    import time
                    retry_delay = 2 ** (attempt - 1)  # Exponential backoff: 1s, 2s, 4s, 8s
                    log.warning(
                        f"[DEBUG] Failed to save {step_name} payload (attempt {attempt}/{max_retries})",
                        f"Error: {str(write_error)[:50]} | Retrying in {retry_delay}s...",
                        visitor_id=visitor_id
                    )
                    time.sleep(retry_delay)
                else:
                    # Final attempt failed
                    raise write_error
    except Exception as e:
        # Don't fail correlation if debug saving fails
        log.warning(f"Failed to save debug payload for {step_name}: {str(e)[:50]}", visitor_id=visitor_id)


async def save_conversation_pairs(
    visitor_id: str,
    pairs: List[Dict],
    logged_pair_hashes: Dict,
    call_ai_api_func: Callable,
    prompt_text: Optional[str] = None,
    visitor_email: Optional[str] = None,
    visitor_name: Optional[str] = None,
    conversation_context: Optional[List[str]] = None,
    transfer_info: Optional[Dict] = None,
    timing_info: Optional[Dict] = None,
    conversation_messages: Optional[List[Dict]] = None,
    conversation_id: Optional[str] = None,
    correlation_tag_manager: Optional[CorrelationTagManager] = None,
    config: Optional[Any] = None,
    visitor_enrichment: Optional[VisitorEnrichment] = None,
    dedup_index: Optional[Any] = None,
    visitor_tracker: Optional[Any] = None,
    profile_manager: Optional[VisitorProfileManager] = None,
    tracker: Optional["CorrelationStepTracker"] = None,
    last_message_timestamp_from_api: Optional[float] = None,
    max_logged_pair_hashes: int = 10000,
    connector: Optional[Any] = None  # BaseConnector for platform-specific tag sync
) -> int:
    """Process conversation Q&A pairs and enrich visitor data.

    Note: Training data collection (needs_training) has been completely removed.
    All Q&A enrichment now goes directly to visitor_data collection.

    Args:
        visitor_id: Visitor ID for logging
        pairs: List of Q&A pair dicts
        logged_pair_hashes: Dict to track duplicates with insertion order (for LRU eviction)
        call_ai_api_func: Async function to call AI API for evaluation
        prompt_text: Optional prompt text for evaluation
        visitor_email: Visitor's email address
        visitor_name: Visitor's name
        conversation_context: Preview of conversation messages
        transfer_info: Transfer details (reason, operator, required)
        timing_info: Response timing metadata (time_of_day, business_hours, duration)
        conversation_messages: Full conversation message list (for flow analysis)
        conversation_id: Conversation ID (for flow analysis)
        correlation_tag_manager: Optional CorrelationTagManager for business intelligence tags
        config: Configuration object (for visitor enrichment settings)
        visitor_enrichment: Optional pre-loaded VisitorEnrichment instance
        dedup_index: Optional pre-loaded DeduplicationIndex (for performance - avoids reloading embedding model)
        visitor_tracker: Optional pre-loaded VisitorQuestionTracker (for performance)
        profile_manager: Optional pre-loaded VisitorProfileManager (for performance - avoids recreating per correlation)
        tracker: Optional CorrelationStepTracker for sequential logging with email
        max_logged_pair_hashes: Maximum size of logged_pair_hashes dict before LRU eviction (default: 10000)

    Returns:
        Total number of pairs saved to database (after deduplication and quality filtering)
    """
    # CRITICAL FIX: Don't early-return when pairs are empty!
    # We still need to run visitor intelligence even when all pairs are duplicates
    # (to extract tags, update visitor profile, and sync tags to Tidio)

    if pairs:
        log.background(
            f"Correlation processing started: {len(pairs)} pairs to process",
            f"Visitor: {visitor_id[:12]}...",
            visitor_id=visitor_id
        )
    else:
        # No pairs to save, but still run visitor intelligence
        if tracker:
            tracker.log(
                "START",
                "No pairs to save (all duplicates?), but continuing for visitor intelligence",
                f"Conversation messages: {len(conversation_messages or [])}"
            )
        else:
            log.correlation(
                "[START] No pairs to save (all duplicates?), but continuing for visitor intelligence",
                f"Conversation messages: {len(conversation_messages or [])}",
                visitor_id=visitor_id,
                email=visitor_email
            )

    # PRE-PHASE (NEW): Visitor Enrichment - Fetch real visitor data from Tidio API
    # STEP CHECK: Enrichment
    visitor_data = None
    enrichment = visitor_enrichment

    if config and hasattr(config, 'correlation') and not config.correlation.steps.get('enrichment', True):
        if tracker:
            tracker.log("SKIPPED", "Enrichment disabled in config", "Skipping visitor data fetch from Tidio API")
        else:
            log.correlation("[SKIPPED] Enrichment disabled in config", "Skipping visitor data fetch from Tidio API", visitor_id=visitor_id, email=visitor_email)
    elif config and hasattr(config, 'visitor_enrichment') and config.visitor_enrichment.enabled:
        if enrichment is None:
            enrichment = VisitorEnrichment(config)

        if tracker:
            tracker.log("ENRICHMENT", "Fetching data from Tidio API")
        else:
            log.correlation("[ENRICHMENT] Fetching data from Tidio API", visitor_id=visitor_id, email=visitor_email)

        visitor_data = await enrichment.fetch_visitor_data(visitor_id, use_cache=True)

        if visitor_data:
            # Override visitor_email and visitor_name with real data
            if visitor_data.get('email') and visitor_data['email'] != 'unknown':
                visitor_email = visitor_data['email']
            if visitor_data.get('name') and visitor_data['name'] != 'Anonymous':
                visitor_name = visitor_data['name']

            # Update tracker with fetched email (CRITICAL for subsequent logs)
            if tracker and visitor_email:
                tracker.set_email(visitor_email)

            if tracker:
                tracker.log(
                    "ENRICHMENT-SUCCESS",
                    "Data fetched successfully",
                    f"Email: {visitor_email} | Name: {visitor_name}"
                )
            else:
                log.correlation(
                    "[ENRICHMENT] Data fetched successfully",
                    f"Email: {visitor_email} | Name: {visitor_name}",
                    visitor_id=visitor_id,
                    email=visitor_email
                )
            
            # DEBUG: Save visitor enrichment data (Step 8)
            _save_debug_payload(
                step_name="step08_enrichment",
                payload={
                    "visitor_id": visitor_id,
                    "source": "tidio_api",
                    "visitor_data": visitor_data,
                    "email": visitor_email,
                    "name": visitor_name
                },
                visitor_id=visitor_id,
                visitor_email=visitor_email,
                config=config
            )
        else:
            if tracker:
                tracker.log("ENRICHMENT", "No data found, using defaults")
            else:
                log.correlation("[ENRICHMENT] No data found, using defaults", visitor_id=visitor_id, email=visitor_email)

    # STEP: Save conversation to MongoDB (full history + message counts)
    # This happens BEFORE Q&A extraction to ensure we capture raw conversation data
    if conversation_messages and conversation_id:
        try:
            loop = asyncio.get_running_loop()

            # Prepare metadata for conversation
            conv_metadata = {}
            if transfer_info:
                conv_metadata['transfer_info'] = transfer_info
            if timing_info:
                conv_metadata['timing_info'] = timing_info

            await loop.run_in_executor(
                None,
                upsert_conversation,
                conversation_id,
                visitor_id,
                conversation_messages,
                visitor_email,
                visitor_name,
                conv_metadata
            )

            if tracker:
                tracker.log(
                    "CONVERSATION-SAVE",
                    "Full conversation saved to MongoDB",
                    f"Conv: {conversation_id[:12]}... | Messages: {len(conversation_messages)}"
                )
            else:
                log.correlation(
                    "[CONVERSATION-SAVE] Full conversation saved to MongoDB",
                    f"Conv: {conversation_id[:12]}... | Messages: {len(conversation_messages)}",
                    visitor_id=visitor_id,
                    email=visitor_email
                )
        except Exception as e:
            log.warning(
                "[CONVERSATION-SAVE] Failed to save conversation",
                f"Error: {str(e)[:50]}",
                visitor_id=visitor_id
            )

    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    # Use pre-loaded deduplication systems if provided (for performance)
    # Otherwise create new instances (backwards compatibility)
    if dedup_index is None or visitor_tracker is None:
        if tracker:
            tracker.log("DEDUPLICATION", "Initializing deduplication systems (local creation)")
        else:
            log.correlation("[DEDUPLICATION] Initializing deduplication systems (local creation)", visitor_id=visitor_id, email=visitor_email)
        reviews_dir = Path(__file__).parent.parent.parent / "reviews"

        if dedup_index is None:
            # Read max_index_size from config (default: 50,000)
            max_index_size = 50000
            if config and hasattr(config, 'deduplication'):
                max_index_size = getattr(config.deduplication, 'max_index_size', 50000)

            # SAFETY: Wrap initialization in try-except to handle MongoDB connection failures
            try:
                dedup_index = DeduplicationIndex(
                    max_index_size=max_index_size  # LRU eviction cap from config
                )
            except Exception as e:
                log.warning(
                    f"Failed to initialize DeduplicationIndex: {str(e)[:100]}",
                    "Deduplication disabled for this correlation (graceful degradation)",
                    visitor_id=visitor_id
                )
                dedup_index = None

        if visitor_tracker is None:
            visitor_tracker = VisitorQuestionTracker(tracker_path=str(reviews_dir / "system" / "visitor_questions.json"))
    else:
        # Using pre-loaded systems from bot startup (embedding model already loaded)
        if tracker:
            tracker.log("DEDUPLICATION", "Using pre-loaded deduplication systems (embedding model cached)")
        else:
            log.correlation("[DEDUPLICATION] Using pre-loaded deduplication systems (embedding model cached)", visitor_id=visitor_id, email=visitor_email)

    # Initialize CorrelationTagManager for business intelligence tags (if not provided)
    if correlation_tag_manager is None:
        try:
            correlation_tag_file = Path(__file__).parent.parent.parent / "Correlation Tags.json"
            if correlation_tag_file.exists():
                correlation_tag_manager = CorrelationTagManager(
                    json_path=str(correlation_tag_file),
                    ai_client=call_ai_api_func
                )
                log.background("Correlation Tag Manager initialized locally (not from cache)", visitor_id=visitor_id)
        except Exception as e:
            log.warning(f"Failed to initialize CorrelationTagManager: {str(e)}", "Business intelligence tagging disabled", visitor_id=visitor_id)
            correlation_tag_manager = None

    # Track questions processed in this batch for in-batch deduplication
    current_batch_questions = set()

    # Track deduplication statistics for debug output
    dedup_stats = {
        "total_pairs_input": len(pairs),
        "duplicates_removed": 0,
        "pairs_after_dedup": 0
    }

    # Track metadata extraction statistics
    metadata_stats = {
        "pairs_with_metadata": 0
    }

    # Track tag management statistics
    tag_stats = {
        "correlation_tags_matched": 0
    }

    if tracker:
        tracker.log(
            "DEDUPLICATION",
            f"Starting Q&A processing loop ({len(pairs)} pairs)",
            "Deduplication → Topics → Language → Tags"
        )
    else:
        log.correlation(
            f"[DEDUPLICATION] Starting Q&A processing loop ({len(pairs)} pairs)",
            "Deduplication → Topics → Language → Tags",
            visitor_id=visitor_id,
            email=visitor_email
        )

    # Log step headers BEFORE loop (only once)
    if tracker:
        tracker.log(
            "DEDUPLICATION",
            "Processing pairs through 4-tier hybrid check",
            "Exact + Fuzzy + Per-Visitor + Embeddings"
        )
        tracker.log(
            "METADATA",
            "Extracting metadata for all pairs",
            "Topics, language"
        )
        tracker.log("TOPICS", "Classifying topics from extracted metadata")
        tracker.log("TAGS-BI", "Matching correlation tags (business intelligence)")
    else:
        log.correlation(
            "[DEDUPLICATION] Processing pairs through 4-tier hybrid check",
            "Exact + Fuzzy + Per-Visitor + Embeddings",
            visitor_id=visitor_id,
            email=visitor_email
        )
        log.correlation(
            "[METADATA] Extracting metadata for all pairs",
            "Topics, language",
            visitor_id=visitor_id,
            email=visitor_email
        )
        log.correlation(
            "[TOPICS] Classifying topics from extracted metadata",
            visitor_id=visitor_id,
            email=visitor_email
        )
        log.correlation(
            "[TAGS-BI] Matching correlation tags (business intelligence)",
            visitor_id=visitor_id,
            email=visitor_email
        )

    for pair_idx, pair in enumerate(pairs, 1):
        # Initialize duplicate flag for this pair (training data deduplication only)
        is_duplicate_for_training = False

        # Ensure pair has minimum required fields
        if not isinstance(pair, dict) or 'question' not in pair:
            log.warning(f"[PAIR {pair_idx}/{len(pairs)}] Skipping invalid pair", f"Missing required fields", visitor_id=visitor_id)
            continue

        # PHASE 1: Detect language FIRST (needed for language-aware deduplication)
        question_text = pair.get('question', '').strip()
        if not question_text:
            log.warning(f"[PAIR {pair_idx}/{len(pairs)}] Skipping empty question", visitor_id=visitor_id)
            continue

        # NOTE: Spam detection removed (low value, rarely catches real spam)
        # Deduplication and quality filtering handle test messages sufficiently

        # Default language code for early deduplication checks
        # Will be confirmed/updated by batched metadata extraction later
        language_code = 'en'

        # Normalize question early (needed for in-batch deduplication tracking)
        question_normalized = f"{question_text.lower().strip()}__{language_code}"

        # PHASE 1: Hybrid Deduplication Check (4-tier: exact + fuzzy + per-visitor + embeddings)
        # STEP CHECK: Deduplication
        deduplication_enabled = config.correlation.steps.get('deduplication', True) if config and hasattr(config, 'correlation') else True

        if not deduplication_enabled:
            if tracker:
                tracker.log(
                    "SKIPPED",
                    "Deduplication disabled in config",
                    f"Question will not be checked against duplicates: {question_text[:40]}..."
                )
            else:
                log.correlation(
                    "[SKIPPED] Deduplication disabled in config",
                    f"Question will not be checked against duplicates: {question_text[:40]}...",
                    visitor_id=visitor_id,
                    email=visitor_email
                )
            duplicate_check = None
        else:
            # Check current batch first (fastest)
            # question_normalized already set above
            if question_normalized in current_batch_questions:
                if tracker:
                    tracker.log(
                        "DEDUPLICATION",
                        "Skipping in-batch duplicate",
                        f"Question: {question_text[:40]}... (language: {language_code})"
                    )
                else:
                    log.correlation(
                        "Deduplication: Skipping in-batch duplicate",
                        f"Question: {question_text[:40]}... (language: {language_code})",
                        visitor_id=visitor_id,
                        email=visitor_email
                    )
                dedup_stats["duplicates_removed"] += 1
                continue

            # Tier 3 Fix: Check per-visitor duplicates (same visitor asking similar question)
            visitor_duplicate_check = await visitor_tracker.check_visitor_duplicate(
                visitor_id=visitor_id,
                new_question=question_text,
                similarity_threshold=0.75  # Lower threshold for per-visitor (catches "I paid..." variations)
            )

            if visitor_duplicate_check:
                matched_text = visitor_duplicate_check.get('matched_question_text', 'unknown')
                similarity = visitor_duplicate_check.get('similarity_score', 0)
                if tracker:
                    tracker.log(
                        "DEDUPLICATION",
                        f"[PAIR {pair_idx}/{len(pairs)}] Per-visitor duplicate detected",
                        f"Match score: {similarity:.2f}"
                    )
                else:
                    log.correlation(
                        f"[PAIR {pair_idx}/{len(pairs)}] Per-visitor duplicate detected",
                        f"Match score: {similarity:.2f}",
                        visitor_id=visitor_id,
                        email=visitor_email
                    )
                dedup_stats["duplicates_removed"] += 1
                continue

            # Check against deduplication index (local hash + fuzzy match + embeddings)
            # SAFETY: Check if dedup_index is None (can happen if initialization failed)
            if dedup_index:
                duplicate_check = await check_duplicate_hybrid(
                    new_question=question_text,
                    dedup_index=dedup_index,
                    visitor_id=visitor_id,
                    language_code=language_code,
                    embedding_threshold=0.90
                )
            else:
                # Skip deduplication if index failed to load (graceful degradation)
                duplicate_check = None

            # TYPE SAFETY: Ensure duplicate_check is a dict (not a coroutine)
            if not isinstance(duplicate_check, dict):
                log.error(
                    f"[DEDUPLICATION] Invalid response type from check_duplicate_hybrid",
                    f"Expected dict, got {type(duplicate_check).__name__}: {str(duplicate_check)[:100]}",
                    visitor_id=visitor_id
                )
                duplicate_check = None

            if duplicate_check and duplicate_check.get('is_duplicate'):
                method = duplicate_check.get('detection_method', 'unknown')
                similarity = duplicate_check.get('similarity_score', 0)
                if tracker:
                    tracker.log(
                        "DEDUPLICATION",
                        f"[PAIR {pair_idx}/{len(pairs)}] Duplicate for training ({method}), will still profile visitor",
                        f"Match score: {similarity:.2f}"
                    )
                else:
                    log.correlation(
                        f"[PAIR {pair_idx}/{len(pairs)}] Duplicate for training ({method}), will still profile visitor",
                        f"Match score: {similarity:.2f}",
                        visitor_id=visitor_id,
                        email=visitor_email
                    )
                dedup_stats["duplicates_removed"] += 1
                is_duplicate_for_training = True  # Flag: skip training data save, continue visitor profiling

        # Hash-based deduplication (exact match within this session - legacy fallback)
        question_key = question_text.lower().strip()
        entry_hash = hash((question_key, pair.get('responder', 'unknown')))

        if entry_hash in logged_pair_hashes:
            if tracker:
                tracker.log(
                    "DEDUPLICATION",
                    f"[PAIR {pair_idx}/{len(pairs)}] Duplicate for training (hash-based), will still profile visitor",
                    f"{question_text[:40]}... (from {pair.get('responder')})"
                )
            else:
                log.correlation(
                    f"[PAIR {pair_idx}/{len(pairs)}] Duplicate for training (hash-based), will still profile visitor",
                    f"{question_text[:40]}... (from {pair.get('responder')})",
                    visitor_id=visitor_id,
                    email=visitor_email
                )
            dedup_stats["duplicates_removed"] += 1
            is_duplicate_for_training = True  # Flag: skip training data save, continue visitor profiling

        # RAM OPTIMIZATION: Enforce size cap on logged_pair_hashes to prevent unbounded growth
        # When dict reaches max size, remove oldest 10% (LRU eviction pattern from grace_period.py)
        if len(logged_pair_hashes) >= max_logged_pair_hashes:
            evict_count = max(1, int(max_logged_pair_hashes * 0.1))  # Remove 10%, minimum 1
            for _ in range(evict_count):
                if logged_pair_hashes:  # Safety check for empty dict
                    oldest_hash = next(iter(logged_pair_hashes))
                    logged_pair_hashes.pop(oldest_hash, None)
            log.debug(
                f"LRU eviction triggered for logged_pair_hashes",
                f"Removed {evict_count} oldest entries | Size: {len(logged_pair_hashes)}/{max_logged_pair_hashes}",
                visitor_id=visitor_id
            )
        logged_pair_hashes[entry_hash] = True

        # Add to current batch for in-batch deduplication
        current_batch_questions.add(question_normalized)
        dedup_stats["pairs_after_dedup"] += 1  # Increment counter for pairs that passed dedup

        # NOTE: QAValidator and AlignmentScorer removed (local rule-based checks not needed)

        # OPTIMIZATION: Call batched metadata extraction here (1 AI call for 4 functions)
        # Replaces: detect_language_metadata, extract_topics, score_question_quality, analyze_sentiment
        # STEP CHECK: Metadata Extraction
        metadata_extraction_enabled = config.correlation.steps.get('metadata_extraction', True) if config and hasattr(config, 'correlation') else True

        if not metadata_extraction_enabled:
            if tracker:
                tracker.log(
                    "SKIPPED",
                    "Metadata extraction disabled in config",
                    "Topics and language will use fallback values"
                )
            else:
                log.correlation(
                    "[SKIPPED] Metadata extraction disabled in config",
                    "Topics and language will use fallback values",
                    visitor_id=visitor_id,
                    email=visitor_email
                )
            # Set fallback values when metadata extraction is skipped
            language_metadata = {"language_code": "en"}
            topic_metadata = {"topics": [], "category": "general", "subtopic": ""}
            all_metadata = None
        else:
            all_metadata = await extract_all_metadata_batched(
                question=pair['question'],
                answer=pair.get('answer', ''),
                call_ai_api_func=call_ai_api_func,
                visitor_id=visitor_id
            )

            if all_metadata:
                metadata_stats["pairs_with_metadata"] += 1

            if not all_metadata:
                log.warning(
                    "Batched metadata extraction failed, using fallbacks",
                    f"Question: {question_text[:40]}...",
                    visitor_id=visitor_id
                )
                # Set fallback values
                language_metadata = {"language_code": "en"}
                topic_metadata = {"topics": [], "category": "general", "subtopic": ""}
            else:
                # Extract fields from batched result
                topic_metadata = all_metadata.get('topics', {})
                language_metadata = all_metadata.get('language', {})

            # Defensive: Unwrap if any field is a list (shouldn't happen after metadata.py fix)
            if isinstance(topic_metadata, list) and len(topic_metadata) > 0:
                topic_metadata = topic_metadata[0] if isinstance(topic_metadata[0], dict) else {}
            if isinstance(language_metadata, list) and len(language_metadata) > 0:
                language_metadata = language_metadata[0] if isinstance(language_metadata[0], dict) else {}

        # Update language_code from batched extraction
        if language_metadata and isinstance(language_metadata, dict):
            language_code = language_metadata.get('language_code', 'en')
        else:
            language_code = 'en'

        # Build entry with enhanced metadata
        entry = {
            "id": str(uuid.uuid4()),
            "timestamp": timestamp,

            # Visitor Info
            "visitor_id": visitor_id,
            "visitor_email": visitor_email or "unknown",
            "visitor_name": visitor_name or "Anonymous",

            # Q&A Content
            "question": pair.get('question', ''),
            "answer": pair.get('answer', ''),
            "responder": pair.get('responder', 'unknown'),
            "confidence": pair.get('confidence', 0.0),

            # PHASE 1: Topic Categorization
            "topic": pair.get('topic'),
            "category": pair.get('category'),
            "subtopic": pair.get('subtopic'),

            # Extraction Metadata
            "extraction_source": pair.get('source', 'time_window'),  # "time_window" or "full_conversation"
            "time_window": pair.get('time_window'),  # Window number if from windowed extraction
            "conversation_length": len(conversation_context) if conversation_context else 0,
        }

        # Add window time range if available
        if 'window_start' in pair and 'window_end' in pair:
            entry["window_time_range"] = {
                "start": datetime.fromtimestamp(pair['window_start']).strftime("%H:%M:%S"),
                "end": datetime.fromtimestamp(pair['window_end']).strftime("%H:%M:%S")
            }

        # Add transfer info if available
        if transfer_info:
            entry["transfer_required"] = transfer_info.get('required', False)
            entry["transfer_reason"] = transfer_info.get('reason')
            entry["transferred_to"] = transfer_info.get('operator')
            entry["was_transferred"] = transfer_info.get('required', False)
            entry["transferred_from"] = "bot" if transfer_info.get('required') else None
            entry["bot_confidence_before_transfer"] = pair.get('confidence') if transfer_info.get('required') else None

        # Add timing info if available
        if timing_info:
            entry["time_of_day"] = timing_info.get('time_of_day')
            entry["is_business_hours"] = timing_info.get('is_business_hours')
            entry["response_time_seconds"] = timing_info.get('response_time_seconds')
            entry["ai_processing_time"] = timing_info.get('ai_processing_time')
            entry["was_cached"] = timing_info.get('was_cached', False)
            entry["day_of_week"] = timing_info.get('day_of_week')
            entry["timezone"] = timing_info.get('timezone')

        # Add conversation context preview (last 5 messages for reference)
        if conversation_context:
            entry["conversation_preview"] = conversation_context[-5:]  # Last 5 messages
            entry["message_number"] = len(conversation_context)  # Position in conversation

        # Add deduplication checks performed (from duplicate_check result)
        if duplicate_check:
            entry["deduplication_checks"] = duplicate_check.get('checks_performed', {})
        else:
            # No check was performed (shouldn't happen, but handle gracefully)
            entry["deduplication_checks"] = {}

        # PHASE 1: Topic Extraction (NOW DONE via batched extraction above)
        # Topics already extracted via batched metadata

        # Use topic_metadata from batched extraction
        if topic_metadata and isinstance(topic_metadata, dict):
            entry["topic"] = topic_metadata.get('topics', [])
            entry["category"] = topic_metadata.get('category')
            entry["subtopic"] = topic_metadata.get('subtopic')
        else:
            # Fallback to None if extraction failed or wrong type
            entry["topic"] = []
            entry["category"] = None
            entry["subtopic"] = None
            if topic_metadata and not isinstance(topic_metadata, dict):
                log.error(f"Topic metadata wrong type: {type(topic_metadata)}", "Using fallback", visitor_id=visitor_id)

        # PHASE 1F: Tag Matching (business intelligence)
        # NOTE: Legacy auto-learning TagManager removed - CorrelationTagManager handles all tagging
        # STEP CHECK: Tag Management
        tag_management_enabled = config.correlation.steps.get('tag_management', True) if config and hasattr(config, 'correlation') else True

        if not tag_management_enabled:
            if tracker:
                tracker.log("SKIPPED", "Tag management disabled in config", "Correlation tags will not be matched")
            else:
                log.correlation("[SKIPPED] Tag management disabled in config", "Correlation tags will not be matched", visitor_id=visitor_id, email=visitor_email)
            entry["correlation_tags"] = []
        else:
            # Correlation Tag Matching (business intelligence)
            if correlation_tag_manager:
                try:
                    correlation_tags = await correlation_tag_manager.match_tags(
                        question=pair['question'],
                        answer=pair.get('answer', ''),
                        use_semantic=True,
                        confidence_threshold=0.60,  # Lowered from 0.70 for better tag coverage
                        visitor_id=visitor_id
                    )

                    if correlation_tags:
                        entry["correlation_tags"] = correlation_tags
                        tag_stats["correlation_tags_matched"] += 1
                    else:
                        entry["correlation_tags"] = []
                except Exception as e:
                    log.warning(f"Phase 1G: Correlation tag matching failed: {str(e)}", visitor_id=visitor_id)
                    entry["correlation_tags"] = []
            else:
                # No correlation tag manager available
                entry["correlation_tags"] = []

        # Add Language Metadata
        if language_metadata and isinstance(language_metadata, dict):
            entry["language_metadata"] = {
                "language_code": language_metadata.get('language_code')
            }

        # Route to appropriate collection based on responder
        responder = pair.get('responder', 'unknown')
        confidence = pair.get('confidence', 0.0)
        # Check BOTH transfer context AND answer content for transfer messages
        was_transferred = (
            (transfer_info and transfer_info.get('required', False)) or  # Transfer context
            pair.get('is_transfer_message', False)  # Content-based detection
        )

        # Save to training data ONLY if not a duplicate
        # Skip training data collection (needs_training feature removed)
        if is_duplicate_for_training:
            if tracker:
                tracker.log(
                    "DEDUPLICATION",
                    f"[PAIR {pair_idx}/{len(pairs)}] Skipping training data save (duplicate)",
                    "Visitor profiling will continue"
                )
            else:
                log.correlation(
                    f"[PAIR {pair_idx}/{len(pairs)}] Skipping training data save (duplicate)",
                    "Visitor profiling will continue",
                    visitor_id=visitor_id,
                    email=visitor_email
                )

        # Add question to deduplication index for future checks (hash-based only)
        # Extract language code from language_metadata
        language_code = entry.get("language_metadata", {}).get("language_code", "en")

        # SAFETY: Check if dedup_index is None (can happen if initialization failed)
        if dedup_index:
            await dedup_index.add_question(
                question=question_text,
                question_id=entry["id"],
                visitor_id=visitor_id,
                language_code=language_code,
                visitor_email=visitor_email
            )
        # else: skip adding to index (correlation still completes)

        # Tier 3 Fix: Add question to per-visitor tracker (rolling window of last 10)
        await visitor_tracker.add_visitor_question(
            visitor_id=visitor_id,
            question=question_text,
            question_id=entry["id"],
            language_code=language_code,
            visitor_email=visitor_email
        )

    # DEBUG: Save deduplication results (Step 3)
    _save_debug_payload(
        step_name="step03_deduplication",
        payload={
            "visitor_id": visitor_id,
            "total_pairs_input": dedup_stats["total_pairs_input"],
            "duplicates_removed": dedup_stats["duplicates_removed"],
            "pairs_after_dedup": dedup_stats["pairs_after_dedup"],
            "dedup_percentage": int((dedup_stats["duplicates_removed"] / dedup_stats["total_pairs_input"] * 100)) if dedup_stats["total_pairs_input"] > 0 else 0
        },
        visitor_id=visitor_id,
        visitor_email=visitor_email,
        config=config
    )

    # DEBUG: Save metadata extraction results (Step 5)
    _save_debug_payload(
        step_name="step05_metadata_extraction",
        payload={
            "visitor_id": visitor_id,
            "pairs_with_metadata": metadata_stats["pairs_with_metadata"],
            "total_pairs_processed": len(pairs)
        },
        visitor_id=visitor_id,
        visitor_email=visitor_email,
        config=config
    )

    # NOTE: step07_validation debug removed (QAValidator and AlignmentScorer removed)

    # DEBUG: Save tag management results (Step 11)
    _save_debug_payload(
        step_name="step11_tag_management",
        payload={
            "visitor_id": visitor_id,
            "correlation_tags_matched": tag_stats["correlation_tags_matched"],
            "total_pairs_processed": len(pairs)
        },
        visitor_id=visitor_id,
        visitor_email=visitor_email,
        config=config
    )

    # NOTE: Flow analysis and cross-reference analysis removed (complex, rarely used, expensive AI calls)
    # These features didn't provide enough value relative to their cost

    # Save to database (using per-tier locks for concurrency)
    # STEP CHECK: Database Save
    database_save_enabled = config.correlation.steps.get('database_save', True) if config and hasattr(config, 'correlation') else True

    # Note: Training data collection (needs_training) has been completely removed
    # All Q&A enrichment now goes directly to visitor_data

    # Update last processed timestamp for this visitor (no lock needed - visitor-specific)
    # CRITICAL FIX: Use the ACTUAL last message timestamp from fresh API
    # This ensures we capture timestamps from ALL message types (operator, visitor, bot)
    # not just from extracted Q&A pairs
    try:
        latest_timestamp = last_message_timestamp_from_api or 0.0
        if latest_timestamp > 0:
            log.correlation(
                "[TIMESTAMP] Saving last processed timestamp",
                f"timestamp={latest_timestamp} (from actual last message in API response)",
                visitor_id=visitor_id
            )
            await loop.run_in_executor(
                None,
                save_correlation_run_timestamp,
                visitor_id,
                latest_timestamp
            )
        else:
            # Fallback: if last_message_timestamp_from_api is 0, try from conversation_messages
            if conversation_messages and len(conversation_messages) > 0:
                fallback_timestamp = max(
                    msg.get('time_sent', 0) for msg in conversation_messages
                )
                if fallback_timestamp > 0:
                    log.correlation(
                        "[TIMESTAMP] Saving last processed timestamp",
                        f"timestamp={fallback_timestamp}",
                        visitor_id=visitor_id
                    )
                    await loop.run_in_executor(
                        None,
                        save_correlation_run_timestamp,
                        visitor_id,
                        fallback_timestamp
                    )
    except Exception as e:
        log.error("Failed to update last processed timestamp", str(e)[:80])

    # DEBUG: Save database save results (Step 14)
    _save_debug_payload(
        step_name="step14_database_save",
        payload={
            "visitor_id": visitor_id,
            "total_saved": 0  # Training data collection removed
        },
        visitor_id=visitor_id,
        visitor_email=visitor_email,
        config=config
    )

    # POST-PHASE (NEW): Update Visitor Profile with Business Intelligence
    # IMPORTANT: Save profiles for ALL visitors (anonymous + identified) for business intelligence
    # RUN EVEN WHEN PAIRS ARE DUPLICATES - we still need to extract tags and update visitor profile!
    # STEP CHECK: Profile Update
    profile_update_enabled = config.correlation.steps.get('profile_update', True) if config and hasattr(config, 'correlation') else True

    if not profile_update_enabled:
        if tracker:
            tracker.log("SKIPPED", "Profile update disabled in config", "Visitor profile and business intelligence will not be updated")
        else:
            log.correlation("[SKIPPED] Profile update disabled in config", "Visitor profile and business intelligence will not be updated", visitor_id=visitor_id, email=visitor_email)
    elif config and hasattr(config, 'visitor_enrichment') and config.visitor_enrichment.enabled:
        # CRITICAL FIX: Run visitor intelligence even when all pairs are duplicates
        # We still need to: (1) Extract tags from conversation (2) Update visitor interest/intent (3) Sync tags to Tidio
        # Use original pairs (before deduplication) for enrichment
        has_conversation = bool(pairs) or bool(conversation_messages)  # Check if we have any conversation data

        if has_conversation:
            try:
                if tracker:
                    tracker.log("VISITOR-INTEL", "Analyzing conversation for business intelligence")
                else:
                    log.correlation("[VISITOR-INTEL] Analyzing conversation for business intelligence", visitor_id=visitor_id, email=visitor_email)

                # OPTIMIZATION: Use cached profile_manager if available, otherwise create new
                if profile_manager is None:
                    profile_manager = VisitorProfileManager()

                existing_profile = await profile_manager.load_profile(visitor_id)

                # Extract existing intelligence if available (for merging across conversations)
                existing_intelligence = None
                if existing_profile:
                    existing_intelligence = {
                        'email_intelligence': existing_profile.get('email_intelligence') or {},
                        'business_intelligence': existing_profile.get('business_intelligence') or {},  # Include for company research skip
                        'needs': existing_profile.get('needs') or {}
                    }
                    if tracker:
                        tracker.log(
                            "VISITOR-INTEL",
                            "Found existing profile (will merge with new data)",
                            f"Existing captcha types: {len((existing_profile.get('needs') or {}).get('captcha_types', []))}"
                        )
                    else:
                        log.correlation(
                            "[VISITOR-INTEL] Found existing profile (will merge with new data)",
                            f"Existing captcha types: {len((existing_profile.get('needs') or {}).get('captcha_types', []))}",
                            visitor_id=visitor_id,
                            email=visitor_email
                        )

                # Analyze conversation for business intelligence
                intelligence = VisitorIntelligence(
                    ai_client=call_ai_api_func,
                    config=config,
                    correlation_tag_manager=correlation_tag_manager  # Pass correlation tag manager
                )
                
                # Use original pairs for visitor intelligence analysis
                # All pairs are processed now (training data collection removed)
                pairs_for_analysis = pairs if pairs else []

                visitor_intel = await intelligence.analyze_conversation(
                    visitor_id=visitor_id,
                    visitor_data=visitor_data,
                    conversation_pairs=pairs_for_analysis,
                    use_web_search=True,  # Enable AI web search for company research
                    existing_intelligence=existing_intelligence,  # Pass existing to skip AI web search
                    conversation_messages=conversation_messages  # Pass raw messages for captcha detection even if pairs are filtered
                )

                # Guard against None - analyze_conversation can return None on error
                if not visitor_intel:
                    visitor_intel = {}
                    log.debug("[VISITOR-INTEL] analyze_conversation returned None", "Using empty dict", visitor_id=visitor_id)

                # Debug: Log what data will be passed to profile update
                log.debug(
                    "[VISITOR-INTEL] Profile update data",
                    f"visitor_data: {bool(visitor_data)} | visitor_intel keys: {list(visitor_intel.keys()) if visitor_intel else 'None'} | pairs: {len(pairs_for_analysis)}",
                    visitor_id=visitor_id
                )

                # Update visitor profile
                await profile_manager.update_visitor_profile(
                    visitor_id=visitor_id,
                    visitor_data=visitor_data,
                    visitor_intelligence=visitor_intel,
                    conversation_pairs=pairs_for_analysis
                )

                if tracker:
                    tracker.log(
                        "VISITOR-INTEL",
                        "Profile updated successfully",
                        f"Email: {visitor_email}"
                    )
                else:
                    log.correlation(
                        "[VISITOR-INTEL] Profile updated successfully",
                        f"Email: {visitor_email}",
                        visitor_id=visitor_id,
                        email=visitor_email
                    )

                # DEBUG: Save profile update results (Step 10)
                _save_debug_payload(
                    step_name="step10_profile_update",
                    payload={
                        "visitor_id": visitor_id,
                        "email": visitor_email,
                        "name": visitor_name,
                        "pairs_analyzed": len(pairs_for_analysis)
                    },
                    visitor_id=visitor_id,
                    visitor_email=visitor_email,
                    config=config
                )

                # DEBUG: Save visitor intelligence analysis (Step 9)
                _save_debug_payload(
                    step_name="step09_visitor_intelligence",
                    payload={
                        "visitor_id": visitor_id,
                        "visitor_email": visitor_email,
                        "needs": visitor_intel.get('needs', {}),
                        "conversation_pairs_count": len(pairs)
                    },
                    visitor_id=visitor_id,
                    visitor_email=visitor_email,
                    config=config
                )

                # STEP 22: Auto-sync correlation tags via connector
                if connector and visitor_intel:
                    try:
                        # Extract tags from visitor intelligence
                        needs = visitor_intel.get('needs', {})
                        tags_data = needs.get('tags', [])
                        min_conf = 0.60
                        if config and hasattr(config, 'tidio_tag_sync'):
                            min_conf = getattr(config.tidio_tag_sync, 'min_confidence', 0.60)

                        tags_to_sync = [
                            {
                                "tag_name": tag.get('tag_name'),
                                "confidence": tag.get('confidence', 0),
                                "category": tag.get('category', '')
                            }
                            for tag in tags_data
                            if isinstance(tag, dict)
                            and tag.get('confidence', 0) >= min_conf
                            and tag.get('tag_name')
                        ]

                        if tags_to_sync:
                            # Use connector's platform-agnostic sync_tags method
                            sync_success = await connector.sync_tags(visitor_id, tags_to_sync)

                            tags_description = f"Synced {len(tags_to_sync)} tags via connector"
                            tag_names = [t['tag_name'] for t in tags_to_sync[:5]]
                            if tag_names:
                                tags_description = f"Synced {len(tags_to_sync)} tags: {', '.join(tag_names)}"
                                if len(tags_to_sync) > 5:
                                    tags_description += f" (+{len(tags_to_sync) - 5} more)"

                            if tracker:
                                tracker.log(
                                    "TAG-SYNC",
                                    "Tags synced via connector",
                                    tags_description if sync_success else "Tag sync failed"
                                )
                            else:
                                if sync_success:
                                    log.correlation(
                                        "[TAG-SYNC] Tags synced via connector",
                                        tags_description,
                                        visitor_id=visitor_id,
                                        email=visitor_email
                                    )
                                else:
                                    log.warning(
                                        "[TAG-SYNC] Connector tag sync returned False",
                                        f"Visitor: {visitor_id[:12]}...",
                                        visitor_id=visitor_id
                                    )

                            # DEBUG: Save tag sync results
                            _save_debug_payload(
                                step_name="step12_tag_sync",
                                payload={
                                    "visitor_id": visitor_id,
                                    "tags_synced_count": len(tags_to_sync),
                                    "tags_synced": tags_to_sync,
                                    "needs": needs,
                                    "conversation_pairs_count": len(pairs),
                                    "min_confidence": min_conf,
                                    "sync_success": sync_success
                                },
                                visitor_id=visitor_id,
                                visitor_email=visitor_email,
                                config=config
                            )

                    except Exception as tag_sync_error:
                        if tracker:
                            tracker.log(
                                "TAG-SYNC",
                                "Failed to sync tags",
                                f"Error: {str(tag_sync_error)[:50]} - continuing without tag sync"
                            )
                        else:
                            log.warning(
                                "[TAG-SYNC] Failed to sync tags",
                                f"Error: {str(tag_sync_error)[:50]} - continuing without tag sync",
                                visitor_id=visitor_id
                            )

            except Exception as e:
                # Full traceback for debugging
                tb = traceback.format_exc()
                log.error("Visitor Intelligence", f"Failed to update profile: {str(e)}", visitor_id=visitor_id)
                log.error("Visitor Intelligence", f"TRACEBACK:\n{tb}", visitor_id=visitor_id)

    # Final summary log
    if tracker:
        tracker.log("COMPLETE", "Correlation complete")
    else:
        log.correlation("[COMPLETE] Correlation complete", visitor_id=visitor_id, email=visitor_email)

    # Correlation complete - no return value needed (training data collection removed)


__all__ = ["save_conversation_pairs"]
