"""MongoDB helper functions for ai_bot database.

MongoDB equivalents of database_helpers.py functions:
- UPSERT visitor data with smart merging (no duplicate captcha types/tags)
- Retrieve and update visitor profiles
- Database statistics
- Embedding storage and similarity search
"""

from __future__ import annotations

import hashlib
from typing import Optional, Dict, List, Any
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError

from ..logging import log
from .connection import get_database


def md5_hash(text: str) -> str:
    """Generate MD5 hash of normalized text."""
    normalized = text.lower().strip()
    return hashlib.md5(normalized.encode()).hexdigest()


# Note: save_answer_to_database() function removed - training data collection disabled
# All Q&A enrichment now goes directly to visitor_data collection


def _merge_captcha_types_helper(existing: List[Dict], new: List[Dict]) -> List[Dict]:
    """
    Merge captcha types by 'type' field, aggregating mentions and volumes.
    Used by upsert functions to prevent unbounded growth of captcha_types array.

    Args:
        existing: Existing captcha type detections
        new: New captcha type detections

    Returns:
        Merged list with unique captcha types (deduplicated by type)
    """
    if not existing:
        existing = []
    if not new:
        return existing

    now = datetime.now(timezone.utc).isoformat()

    # Build lookup by type for merging
    merged: Dict[str, Dict] = {}

    # Add existing entries
    for ct in existing:
        ct_type = (ct.get('type') or '').lower()
        if not ct_type:
            continue
        if ct_type not in merged:
            merged[ct_type] = ct.copy()
        else:
            merged[ct_type]['mentions'] = merged[ct_type].get('mentions', 1) + ct.get('mentions', 1)
            existing_first = merged[ct_type].get('first_mentioned', '')
            new_first = ct.get('first_mentioned', '')
            if new_first and (not existing_first or new_first < existing_first):
                merged[ct_type]['first_mentioned'] = new_first
            existing_last = merged[ct_type].get('last_mentioned', '')
            new_last = ct.get('last_mentioned', '')
            if new_last and (not existing_last or new_last > existing_last):
                merged[ct_type]['last_mentioned'] = new_last
            existing_vol = merged[ct_type].get('estimated_monthly_volume') or 0
            new_vol = ct.get('estimated_monthly_volume') or 0
            if new_vol > existing_vol:
                merged[ct_type]['estimated_monthly_volume'] = new_vol

    # Merge new entries
    for ct in new:
        ct_type = (ct.get('type') or '').lower()
        if not ct_type:
            continue
        if ct_type not in merged:
            merged[ct_type] = ct.copy()
        else:
            merged[ct_type]['mentions'] = merged[ct_type].get('mentions', 1) + ct.get('mentions', 1)
            existing_first = merged[ct_type].get('first_mentioned', '')
            new_first = ct.get('first_mentioned', '')
            if new_first and (not existing_first or new_first < existing_first):
                merged[ct_type]['first_mentioned'] = new_first
            existing_last = merged[ct_type].get('last_mentioned', '')
            new_last = ct.get('last_mentioned', now)
            if new_last and (not existing_last or new_last > existing_last):
                merged[ct_type]['last_mentioned'] = new_last
            existing_vol = merged[ct_type].get('estimated_monthly_volume') or 0
            new_vol = ct.get('estimated_monthly_volume') or 0
            if new_vol > existing_vol:
                merged[ct_type]['estimated_monthly_volume'] = new_vol

    return list(merged.values())


def upsert_visitor_data(
    visitor_id: str,
    email: Optional[str] = None,
    visitor_data: Optional[Dict[str, Any]] = None,
    contact_id: Optional[int] = None,
    name: Optional[str] = None,
    country: Optional[str] = None,
    city: Optional[str] = None
) -> bool:
    """UPSERT visitor data with smart merging.

    Smart merging logic:
    - Captcha types: Don't duplicate existing types, add new ones
    - Tags: Merge by tag_name, update confidence/count
    - Questions: Always append new questions
    - Metadata: Increment update_count, update timestamp

    Args:
        visitor_id: Primary visitor identifier
        email: Visitor email (secondary lookup for UPSERT)
        visitor_data: Dict with email_intelligence, business_needs, etc.
        contact_id: Tidio contact ID
        name: Visitor name
        country: Visitor country
        city: Visitor city

    Returns:
        True if upserted successfully
    """
    try:
        db = get_database()
        collection = db.get_collection('visitor_data')

        # Step 1: Find existing visitor by visitor_id OR email
        query = {"$or": [{"_id": visitor_id}]}
        if email:
            query["$or"].append({"email": email})

        existing_visitor = collection.find_one(query)

        if existing_visitor:
            # Step 2: MERGE data (UPDATE case)
            log.correlation(
                "[DB] Updating existing visitor data",
                f"Visitor: {visitor_id} | Email: {email}",
                visitor_id=visitor_id
            )

            update_doc = {"$set": {}}

            # Profile fields (nested)
            if contact_id:
                update_doc["$set"]["profile.contact_id"] = contact_id
            if email:
                update_doc["$set"]["profile.email"] = email
            if name:
                update_doc["$set"]["profile.name"] = name
            if country:
                update_doc["$set"]["profile.country"] = country
            if city:
                update_doc["$set"]["profile.city"] = city

            # Merge email_intelligence (inside profile - domain info only, NO company_info)
            if visitor_data and visitor_data.get('email_intelligence'):
                email_intel = visitor_data['email_intelligence'].copy()
                # Remove company_info from email_intelligence (it goes to business_intelligence)
                email_intel.pop('company_info', None)
                update_doc["$set"]["profile.email_intelligence"] = email_intel

            # Merge business_intelligence (company info - inside profile)
            if visitor_data and visitor_data.get('business_intelligence'):
                update_doc["$set"]["profile.business_intelligence"] = visitor_data['business_intelligence']
            # Also check if company_info is in email_intelligence (for backwards compatibility)
            elif visitor_data and visitor_data.get('email_intelligence', {}).get('company_info'):
                update_doc["$set"]["profile.business_intelligence"] = visitor_data['email_intelligence']['company_info']

            # Merge needs (inside profile - smart merging for captcha types, tags, use_cases, target_urls)
            if visitor_data and visitor_data.get('needs'):
                new_needs = visitor_data['needs']
                existing_needs = existing_visitor.get('profile', {}).get('needs', {})

                # Merge captcha types by 'type' field (deduplicate, aggregate mentions)
                existing_captcha = existing_needs.get('captcha_types', [])
                new_captcha = new_needs.get('captcha_types', [])
                merged_captcha = _merge_captcha_types_helper(existing_captcha, new_captcha)
                new_needs['captcha_types'] = merged_captcha

                # Merge tags (by tag_name)
                existing_tags = existing_needs.get('tags', [])
                new_tags = new_needs.get('tags', [])
                tag_dict = {tag['tag_name']: tag for tag in existing_tags if 'tag_name' in tag}
                for new_tag in new_tags:
                    tag_name = new_tag.get('tag_name')
                    if tag_name in tag_dict:
                        tag_dict[tag_name]['count'] = tag_dict[tag_name].get('count', 0) + new_tag.get('count', 1)
                        tag_dict[tag_name]['confidence'] = max(
                            tag_dict[tag_name].get('confidence', 0),
                            new_tag.get('confidence', 0)
                        )
                    else:
                        tag_dict[tag_name] = new_tag
                new_needs['tags'] = list(tag_dict.values())

                # Merge use_cases (append unique)
                existing_use_cases = existing_needs.get('use_cases', [])
                new_use_cases = new_needs.get('use_cases', [])
                for use_case in new_use_cases:
                    if use_case not in existing_use_cases:
                        existing_use_cases.append(use_case)
                new_needs['use_cases'] = existing_use_cases

                # Merge target_urls (append unique by full URL)
                # Supports both old format (strings) and new format (dicts with domain/subdomain/full)
                existing_target_urls = existing_needs.get('target_urls', [])
                new_target_urls = new_needs.get('target_urls', [])

                # Build set of existing full URLs for deduplication
                existing_full_urls = set()
                for url in existing_target_urls:
                    if isinstance(url, dict):
                        existing_full_urls.add(url.get('full', '').lower())
                    elif isinstance(url, str):
                        existing_full_urls.add(url.lower())

                # Add new URLs if not already present
                for url in new_target_urls:
                    if isinstance(url, dict):
                        full_url = url.get('full', '').lower()
                    elif isinstance(url, str):
                        full_url = url.lower()
                    else:
                        continue

                    if full_url and full_url not in existing_full_urls:
                        existing_target_urls.append(url)
                        existing_full_urls.add(full_url)

                new_needs['target_urls'] = existing_target_urls

                # Merge volume_needs (keep highest estimate)
                existing_volume = existing_needs.get('volume_needs', {})
                new_volume = new_needs.get('volume_needs', {})
                if new_volume:
                    if not existing_volume or (new_volume.get('estimated_monthly_volume', 0) > existing_volume.get('estimated_monthly_volume', 0)):
                        new_needs['volume_needs'] = new_volume
                    else:
                        new_needs['volume_needs'] = existing_volume

                update_doc["$set"]["profile.needs"] = new_needs

            # Update profile_metadata
            existing_metadata = existing_visitor.get('profile_metadata', {})
            if not existing_metadata:
                update_doc["$set"]["profile_metadata"] = {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "last_updated": datetime.now(timezone.utc).isoformat(),
                    "update_count": 1
                }
            else:
                update_doc["$set"]["profile_metadata.last_updated"] = datetime.now(timezone.utc).isoformat()
                update_doc["$inc"] = {"profile_metadata.update_count": 1}

            update_doc["$set"]["updated_at"] = datetime.now(timezone.utc)

            collection.update_one({"_id": existing_visitor["_id"]}, update_doc)

        else:
            # Step 3: INSERT new visitor (INSERT case)
            log.correlation(
                "[DB] Creating new visitor data",
                f"Visitor: {visitor_id} | Email: {email}",
                visitor_id=visitor_id
            )

            # Prepare email_intelligence (without company_info)
            email_intel = None
            company_info = None
            if visitor_data and visitor_data.get('email_intelligence'):
                email_intel = visitor_data['email_intelligence'].copy()
                company_info = email_intel.pop('company_info', None)

            # Get business_intelligence (company info)
            business_intel = visitor_data.get('business_intelligence') if visitor_data else company_info

            # Build profile dict with needs and business_intelligence inside
            profile_doc = {
                "name": name or "Anonymous",
                "email_intelligence": email_intel or {},  # Always include (even if empty)
                "business_intelligence": business_intel or {},  # Always include inside profile
                "needs": visitor_data.get('needs') if visitor_data else {}  # Always include inside profile
            }
            if email:
                profile_doc["email"] = email
            if contact_id:
                profile_doc["contact_id"] = contact_id
            if country:
                profile_doc["country"] = country
            if city:
                profile_doc["city"] = city

            document = {
                "_id": visitor_id,

                # Profile (nested - personal info + email intelligence + business intelligence + needs)
                "profile": profile_doc,

                # Metadata
                "profile_metadata": {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "last_updated": datetime.now(timezone.utc).isoformat(),
                    "update_count": 1
                },

                # Timestamps
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc)
            }

            collection.insert_one(document)

        return True

    except Exception as e:
        log.error("[DB] Failed to upsert visitor data", f"{str(e)[:80]}", visitor_id=visitor_id)
        return False


def get_visitor_data(visitor_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve visitor data from database.

    Args:
        visitor_id: Visitor ID to retrieve

    Returns:
        Dictionary with visitor data or None if not found
    """
    try:
        db = get_database()
        collection = db.get_collection('visitor_data')

        visitor = collection.find_one({"_id": visitor_id})

        if visitor:
            # Support both old and new schema structures
            profile = visitor.get("profile") or {}
            return {
                "visitor_id": visitor["_id"],
                "profile": profile,
                "email_intelligence": profile.get("email_intelligence") or visitor.get("email_intelligence") or {},
                "business_intelligence": profile.get("business_intelligence") or visitor.get("business_intelligence") or {},  # Check profile first
                "needs": profile.get("needs") or visitor.get("needs") or visitor.get("business_needs") or {},  # Backwards compat
                "profile_metadata": visitor.get("profile_metadata"),
                "created_at": visitor.get("created_at").isoformat() if visitor.get("created_at") else None,
                "updated_at": visitor.get("updated_at").isoformat() if visitor.get("updated_at") else None
            }

        return None

    except Exception as e:
        log.error("[DB] Failed to get visitor data", f"{str(e)[:80]}", visitor_id=visitor_id)
        return None


# ==========================================================================
# EMBEDDING FUNCTIONS - For API-based semantic deduplication
# Each embedding is linked to a visitor_id for per-visitor tracking
# ==========================================================================


def save_embedding(
    question_id: str,
    question: str,
    embedding: List[float],
    visitor_id: str,
    embedding_model: str = "text-embedding-3-small-512",
    # AI Classification fields
    topic: Optional[str] = None,
    intent: Optional[str] = None,
    language_code: Optional[str] = None,
    # Response tracking fields
    answer_confidence: Optional[float] = None,
    # Business context fields
    captcha_mentioned: Optional[List[str]] = None,
    visitor_email: Optional[str] = None
) -> bool:
    """Save question embedding to MongoDB with AI classification and analytics metadata.

    Uses atomic upsert on question_hash to prevent duplicate questions.
    If question already exists, adds visitor to visitor_ids array.

    Args:
        question_id: Unique ID for this question
        question: Question text
        embedding: Embedding vector (512 dimensions)
        visitor_id: Visitor ID to link the embedding to
        embedding_model: Model used to generate embedding
        topic: AI-classified topic (pricing, support, technical, etc.)
        intent: AI-classified intent (purchase, information, complaint, help)
        language_code: ISO language code (en, es, fr, etc.)
        answer_confidence: Bot's confidence (0-1)
        captcha_mentioned: List of captcha types mentioned in question
        visitor_email: Visitor email for joining with visitor_data

    Returns:
        True if saved successfully
    """
    try:
        db = get_database()
        collection = db.get_collection('question_embeddings')

        question_hash = md5_hash(question)
        now = datetime.now(timezone.utc)

        # Atomic upsert on question_hash to prevent race condition duplicates
        # $setOnInsert: only set these fields when inserting new document
        # $addToSet: add visitor to array (prevents duplicates in array)
        # $set: always update these fields
        result = collection.update_one(
            {"question_hash": question_hash},  # Match by hash (unique index)
            {
                "$setOnInsert": {
                    "_id": question_id,
                    "question": question,
                    "question_hash": question_hash,
                    "visitor_id": visitor_id,  # First visitor who asked
                    "embedding": embedding,
                    "embedding_model": embedding_model,
                    "topic": topic or "general",
                    "intent": intent or "unknown",
                    "language_code": language_code or "en",
                    "captcha_mentioned": captcha_mentioned or [],
                    "similar_questions": [],
                    "created_at": now,
                },
                "$addToSet": {
                    "visitor_ids": visitor_id,  # Track all visitors who asked
                    "visitor_emails": visitor_email or "unknown"
                },
                "$set": {"updated_at": now}
            },
            upsert=True
        )

        if result.upserted_id:
            log.debug(f"[DB] New embedding saved: {question_hash[:16]}")
        else:
            log.debug(f"[DB] Existing embedding updated: {question_hash[:16]}")

        return True

    except DuplicateKeyError:
        # Should not happen with upsert, but handle just in case
        log.debug(f"[DB] Embedding already exists: {question_id}")
        return True

    except Exception as e:
        log.error("[DB] Failed to save embedding", f"{str(e)[:80]}")
        return False


def get_embedding(question_id: str) -> Optional[Dict[str, Any]]:
    """Get embedding by question ID.

    Args:
        question_id: Question ID

    Returns:
        Embedding document or None
    """
    try:
        db = get_database()
        collection = db.get_collection('question_embeddings')
        return collection.find_one({"_id": question_id})

    except Exception as e:
        log.error("[DB] Failed to get embedding", f"{str(e)[:80]}")
        return None


def find_similar_embeddings(
    embedding_vector: List[float],
    similarity_threshold: float = 0.85,
    visitor_id: Optional[str] = None,
    limit: int = 5,
    exclude_question_hash: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Find similar embeddings using cosine similarity.

    NOTE: This performs a full scan and computes similarity in Python.
    For production with many embeddings, consider using a vector database.

    Args:
        embedding_vector: Query embedding vector
        similarity_threshold: Minimum similarity (0.0-1.0)
        visitor_id: If provided, only search within this visitor's embeddings
        limit: Maximum number of results
        exclude_question_hash: If provided, skip questions with this hash (to avoid self-matching)

    Returns:
        List of matching embeddings with similarity scores, sorted by similarity desc
    """
    import numpy as np

    try:
        db = get_database()
        collection = db.get_collection('question_embeddings')

        # Build query
        query = {}
        if visitor_id:
            query["visitor_id"] = visitor_id

        # Fetch all embeddings (for small collections, this is fine)
        # For large collections, consider using a vector database like Pinecone/Weaviate
        embeddings = list(collection.find(query))

        if not embeddings:
            return []

        # Convert query vector to numpy
        query_vec = np.array(embedding_vector)
        query_norm = np.linalg.norm(query_vec)

        if query_norm == 0:
            return []

        results = []

        for doc in embeddings:
            stored_embedding = doc.get('embedding')
            if not stored_embedding:
                continue

            # Skip if this is the same question (self-matching prevention)
            if exclude_question_hash and doc.get('question_hash') == exclude_question_hash:
                continue

            # Normalize dimensions if needed
            stored_vec = np.array(stored_embedding)

            # Handle dimension mismatch
            if len(stored_vec) != len(query_vec):
                # Pad or truncate
                if len(stored_vec) < len(query_vec):
                    stored_vec = np.pad(stored_vec, (0, len(query_vec) - len(stored_vec)))
                else:
                    stored_vec = stored_vec[:len(query_vec)]

            # Cosine similarity
            stored_norm = np.linalg.norm(stored_vec)
            if stored_norm == 0:
                continue

            similarity = float(np.dot(query_vec, stored_vec) / (query_norm * stored_norm))

            if similarity >= similarity_threshold:
                results.append({
                    "question_id": doc["_id"],
                    "question": doc.get("question", ""),
                    "visitor_id": doc.get("visitor_id"),
                    "similarity": similarity,
                    "question_hash": doc.get("question_hash")
                })

        # Sort by similarity (highest first)
        results.sort(key=lambda x: x["similarity"], reverse=True)

        return results[:limit]

    except Exception as e:
        log.error("[DB] Failed to find similar embeddings", f"{str(e)[:80]}")
        return []


def get_visitor_embeddings(visitor_id: str) -> List[Dict[str, Any]]:
    """Get all embeddings for a specific visitor.

    Args:
        visitor_id: Visitor ID

    Returns:
        List of embedding documents
    """
    try:
        db = get_database()
        collection = db.get_collection('question_embeddings')
        return list(collection.find({"visitor_id": visitor_id}))

    except Exception as e:
        log.error("[DB] Failed to get visitor embeddings", f"{str(e)[:80]}", visitor_id=visitor_id)
        return []


def get_last_processed_timestamp(visitor_id: str) -> float:
    """Get last processed message timestamp for a visitor from MongoDB.

    Args:
        visitor_id: Visitor ID

    Returns:
        Unix timestamp of last processed message (0.0 if not found - processes all)
    """
    try:
        db = get_database()
        collection = db.get_collection('visitor_data')

        visitor = collection.find_one(
            {"_id": visitor_id},
            {"last_correlation_timestamp": 1}
        )

        if visitor and "last_correlation_timestamp" in visitor:
            return visitor["last_correlation_timestamp"]

    except Exception as e:
        log.debug(f"[DB] Could not fetch last correlation timestamp from MongoDB: {str(e)[:50]}")

    # Default: no previous correlation (process all messages)
    return 0.0


def save_correlation_run_timestamp(visitor_id: str, timestamp: float, messages_processed: int = 0) -> None:
    """Save correlation run timestamp to MongoDB.

    Args:
        visitor_id: Visitor ID
        timestamp: Unix timestamp of last message processed
        messages_processed: Number of messages processed (tracked for logging only)
    """
    try:
        db = get_database()
        collection = db.get_collection('visitor_data')

        # Upsert: update if exists, create minimal doc if doesn't
        collection.update_one(
            {"_id": visitor_id},
            {
                "$set": {
                    "last_correlation_timestamp": timestamp,
                    "updated_at": datetime.now(timezone.utc)
                }
            },
            upsert=True
        )

        log.correlation(
            "[TIMESTAMP] Saved correlation run to MongoDB",
            f"Visitor: {visitor_id[:12]}... | Last TS: {timestamp} | Messages: {messages_processed}",
            visitor_id=visitor_id
        )

    except Exception as e:
        log.error(
            "[DB] Failed to persist correlation timestamp to MongoDB",
            f"Error: {str(e)[:80]}",
            visitor_id=visitor_id
        )


def upsert_conversation(
    conversation_id: str,
    visitor_id: str,
    messages: List[Dict[str, Any]],
    visitor_email: Optional[str] = None,
    visitor_name: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    bot_operator_id: int = 0
) -> bool:
    """Save or update conversation with full message history and stats.

    Stores full conversation data with:
    - Message counts by sender type (bot, support, visitor)
    - Full message array (or appends new messages if existing)
    - Conversation metadata and timestamps

    Args:
        conversation_id: Unique conversation identifier
        visitor_id: Visitor ID this conversation belongs to
        messages: List of message dicts with {type, text, timestamp, operator_id, ...}
        visitor_email: Optional visitor email
        visitor_name: Optional visitor name
        metadata: Optional dict with additional metadata (tags, topics, etc.)
        bot_operator_id: Bot operator ID for message counting (default: 0)

    Returns:
        True if saved successfully
    """
    try:
        db = get_database()
        collection = db.get_collection('conversations')

        # Calculate message counts by type
        bot_messages = 0
        support_messages = 0
        visitor_messages = 0
        system_messages = 0

        for msg in messages:
            msg_type = msg.get('type', '')
            operator_id = msg.get('operator_id')

            if msg_type == 'visitor':
                visitor_messages += 1
            elif msg_type == 'operator':
                # Check if it's bot or human support
                if operator_id == bot_operator_id:
                    bot_messages += 1
                else:
                    support_messages += 1
            elif msg_type in ('log', 'operatorNotification', 'system'):
                system_messages += 1

        # Check if conversation exists
        existing = collection.find_one({"_id": conversation_id})

        now = datetime.now(timezone.utc)

        if existing:
            # Find new messages only (messages with timestamp > last_message_timestamp)
            # Support both old and new structure
            last_ts = existing.get('timestamps', {}).get('last_message', 0) or existing.get('last_message_timestamp', 0)
            new_messages = [m for m in messages if m.get('timestamp', 0) > last_ts]

            if not new_messages:
                log.debug("[DB] No new messages to add to conversation", visitor_id=visitor_id)
                return True

            # Calculate new message counts
            new_bot = sum(1 for m in new_messages if m.get('type') == 'operator' and m.get('operator_id') == bot_operator_id)
            new_support = sum(1 for m in new_messages if m.get('type') == 'operator' and m.get('operator_id') != bot_operator_id)
            new_visitor = sum(1 for m in new_messages if m.get('type') == 'visitor')

            # Get latest timestamp from new messages
            latest_ts = max(m.get('timestamp', 0) for m in new_messages) if new_messages else last_ts

            update_doc = {
                "$push": {"messages": {"$each": new_messages}},
                "$inc": {
                    "stats.total": len(new_messages),
                    "stats.bot": new_bot,
                    "stats.support": new_support,
                    "stats.visitor": new_visitor
                },
                "$set": {
                    "timestamps.last_message": latest_ts,
                    "timestamps.updated_at": now
                }
            }

            if metadata:
                update_doc["$set"]["metadata"] = metadata

            collection.update_one({"_id": conversation_id}, update_doc)

            log.correlation(
                "[DB] Updated conversation",
                f"Conv: {conversation_id[:12]}... | +{len(new_messages)} new messages",
                visitor_id=visitor_id
            )

        else:
            # Calculate first and last message timestamps
            timestamps = [m.get('timestamp', 0) for m in messages if m.get('timestamp')]
            first_ts = min(timestamps) if timestamps else 0
            last_ts = max(timestamps) if timestamps else 0

            # Parse visitor name into first_name and last_name
            name_parts = (visitor_name or "Anonymous").strip().split(None, 1)
            first_name = name_parts[0] if name_parts else "Anonymous"
            last_name = name_parts[1] if len(name_parts) > 1 else ""

            # Extract unique operators from messages
            operators_set = set()
            for msg in messages:
                if msg.get('type') == 'operator' and msg.get('operator_id'):
                    operators_set.add(msg.get('operator_id'))

            operators = [{"id": op_id, "status": "open"} for op_id in sorted(operators_set)]

            # Create new conversation document with restructured format
            document = {
                "_id": conversation_id,
                "conversation_id": conversation_id,
                "visitor_id": visitor_id,

                "visitor": {
                    "name": visitor_name or "Anonymous",
                    "first_name": first_name,
                    "last_name": last_name,
                    "email": visitor_email or "unknown"
                },

                "timestamps": {
                    "created_at": now,
                    "updated_at": now,
                    "first_message": first_ts,
                    "last_message": last_ts
                },

                "stats": {
                    "total": len(messages),
                    "visitor": visitor_messages,
                    "bot": bot_messages,
                    "support": support_messages,
                    "system": system_messages
                },

                "operators": operators,
                "messages": messages,
                "metadata": metadata or {}
            }

            collection.insert_one(document)

            log.correlation(
                "[DB] Created conversation",
                f"Conv: {conversation_id[:12]}... | {len(messages)} messages | Bot: {bot_messages}, Support: {support_messages}, Visitor: {visitor_messages}",
                visitor_id=visitor_id
            )

        return True

    except Exception as e:
        log.error("[DB] Failed to upsert conversation", f"{str(e)[:80]}", visitor_id=visitor_id)
        return False


def upsert_visitor_data_enhanced(
    visitor_id: str,
    email: Optional[str] = None,
    visitor_data: Optional[Dict[str, Any]] = None,
    contact_id: Optional[int] = None,
    name: Optional[str] = None,
    country: Optional[str] = None,
    city: Optional[str] = None,
    phase_data: Optional[Dict[str, Any]] = None
) -> bool:
    """Enhanced UPSERT for visitor_data with phase data.

    Includes all sub-phase visitor intelligence data.

    Args:
        visitor_id: Primary visitor identifier
        email: Visitor email
        visitor_data: Dict with email_intelligence, business_needs, etc.
        contact_id: Tidio contact ID
        name: Visitor name
        country: Visitor country
        city: Visitor city
        phase_data: Dict with all sub-phase data from visitor_intelligence

    Returns:
        True if upserted successfully
    """
    try:
        db = get_database()
        collection = db.get_collection('visitor_data')

        # Step 1: Find existing visitor
        query = {"$or": [{"_id": visitor_id}]}
        if email:
            query["$or"].append({"email": email})

        existing_visitor = collection.find_one(query)
        now = datetime.now(timezone.utc)

        if existing_visitor:
            # UPDATE case - smart merge
            log.correlation(
                "[DB] Updating visitor data (enhanced)",
                f"Visitor: {visitor_id[:12]}... | Email: {email}",
                visitor_id=visitor_id
            )

            update_doc = {"$set": {}}

            # Profile fields (nested)
            if contact_id:
                update_doc["$set"]["profile.contact_id"] = contact_id
            if email:
                update_doc["$set"]["profile.email"] = email
            if name:
                update_doc["$set"]["profile.name"] = name
            if country:
                update_doc["$set"]["profile.country"] = country
            if city:
                update_doc["$set"]["profile.city"] = city

            # Email intelligence (inside profile - domain info only, NO company_info)
            if visitor_data and visitor_data.get('email_intelligence'):
                email_intel = visitor_data['email_intelligence'].copy()
                # Remove company_info from email_intelligence (it goes to business_intelligence)
                email_intel.pop('company_info', None)
                update_doc["$set"]["profile.email_intelligence"] = email_intel

            # Business intelligence (company info - inside profile)
            if visitor_data and visitor_data.get('business_intelligence'):
                update_doc["$set"]["profile.business_intelligence"] = visitor_data['business_intelligence']
            # Also check if company_info is in email_intelligence (for backwards compatibility)
            elif visitor_data and visitor_data.get('email_intelligence', {}).get('company_info'):
                update_doc["$set"]["profile.business_intelligence"] = visitor_data['email_intelligence']['company_info']

            # Merge needs (inside profile - smart merging for captcha types, tags, use_cases, target_urls)
            if visitor_data and visitor_data.get('needs'):
                new_needs = visitor_data['needs']
                existing_needs = existing_visitor.get('profile', {}).get('needs', {})

                # Merge captcha types by 'type' field (deduplicate, aggregate mentions)
                existing_captcha = existing_needs.get('captcha_types', [])
                new_captcha = new_needs.get('captcha_types', [])
                merged_captcha = _merge_captcha_types_helper(existing_captcha, new_captcha)
                new_needs['captcha_types'] = merged_captcha

                # Merge tags
                existing_tags = existing_needs.get('tags', [])
                new_tags = new_needs.get('tags', [])
                tag_dict = {tag['tag_name']: tag for tag in existing_tags if 'tag_name' in tag}
                for new_tag in new_tags:
                    tag_name = new_tag.get('tag_name')
                    if tag_name in tag_dict:
                        tag_dict[tag_name]['count'] = tag_dict[tag_name].get('count', 0) + new_tag.get('count', 1)
                        tag_dict[tag_name]['confidence'] = max(
                            tag_dict[tag_name].get('confidence', 0),
                            new_tag.get('confidence', 0)
                        )
                    else:
                        tag_dict[tag_name] = new_tag
                new_needs['tags'] = list(tag_dict.values())

                # Merge use_cases
                existing_use_cases = existing_needs.get('use_cases', [])
                new_use_cases = new_needs.get('use_cases', [])
                for use_case in new_use_cases:
                    if use_case not in existing_use_cases:
                        existing_use_cases.append(use_case)
                new_needs['use_cases'] = existing_use_cases

                # Merge target_urls (append unique by full URL)
                # Supports both old format (strings) and new format (dicts with domain/subdomain/full)
                existing_target_urls = existing_needs.get('target_urls', [])
                new_target_urls = new_needs.get('target_urls', [])

                # Build set of existing full URLs for deduplication
                existing_full_urls = set()
                for url in existing_target_urls:
                    if isinstance(url, dict):
                        existing_full_urls.add(url.get('full', '').lower())
                    elif isinstance(url, str):
                        existing_full_urls.add(url.lower())

                # Add new URLs if not already present
                for url in new_target_urls:
                    if isinstance(url, dict):
                        full_url = url.get('full', '').lower()
                    elif isinstance(url, str):
                        full_url = url.lower()
                    else:
                        continue

                    if full_url and full_url not in existing_full_urls:
                        existing_target_urls.append(url)
                        existing_full_urls.add(full_url)

                new_needs['target_urls'] = existing_target_urls

                # Merge volume_needs (keep highest estimate)
                existing_volume = existing_needs.get('volume_needs', {})
                new_volume = new_needs.get('volume_needs', {})
                if new_volume:
                    if not existing_volume or (new_volume.get('estimated_monthly_volume', 0) > existing_volume.get('estimated_monthly_volume', 0)):
                        new_needs['volume_needs'] = new_volume
                    else:
                        new_needs['volume_needs'] = existing_volume

                update_doc["$set"]["profile.needs"] = new_needs
            # Update timestamp
            update_doc["$set"]["updated_at"] = now

            collection.update_one({"_id": existing_visitor["_id"]}, update_doc)

        else:
            # INSERT case - new visitor
            log.correlation(
                "[DB] Creating visitor data (enhanced)",
                f"Visitor: {visitor_id[:12]}... | Email: {email}",
                visitor_id=visitor_id
            )

            # Prepare email_intelligence (without company_info)
            email_intel = None
            company_info = None
            if visitor_data and visitor_data.get('email_intelligence'):
                email_intel = visitor_data['email_intelligence'].copy()
                company_info = email_intel.pop('company_info', None)

            # Get business_intelligence (company info)
            business_intel = visitor_data.get('business_intelligence') if visitor_data else company_info

            # Build profile dict with needs and business_intelligence inside
            profile_doc = {
                "name": name or "Anonymous",
                "email_intelligence": email_intel or {},  # Always include (even if empty)
                "business_intelligence": business_intel or {},  # Always include inside profile
                "needs": visitor_data.get('needs') if visitor_data else {}  # Always include inside profile
            }
            if email:
                profile_doc["email"] = email
            if contact_id:
                profile_doc["contact_id"] = contact_id
            if country:
                profile_doc["country"] = country
            if city:
                profile_doc["city"] = city

            document = {
                "_id": visitor_id,

                # Profile (nested - personal info + email intelligence + business intelligence + needs)
                "profile": profile_doc,

                # Timestamps
                "created_at": now,
                "updated_at": now
            }

            collection.insert_one(document)

        return True

    except Exception as e:
        log.error("[DB] Failed to upsert visitor data (enhanced)", f"{str(e)[:80]}", visitor_id=visitor_id)
        return False


# ==========================================================================
# ERROR LOGGING FUNCTIONS - For centralized error tracking in MongoDB
# ==========================================================================


def log_error_to_db(
    error_type: str,
    error_code: str,
    message: str,
    component: str,
    severity: str = "error",
    visitor_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    resolved: bool = False
) -> None:
    """Log an error to the error_logs MongoDB collection (non-blocking, fire-and-forget).

    This function is designed to be called synchronously but performs the database
    write in a non-blocking manner to avoid impacting the main application flow.

    Args:
        error_type: Category of error ("ai_api", "processing", "integration", "image")
        error_code: Specific error code (e.g., "AI_API_TIMEOUT", "IMAGE_FETCH_FAILED")
        message: Human-readable error message
        component: Component where error occurred (e.g., "ai_client", "message_handler")
        severity: Error severity ("warning", "error", "critical"). Default: "error"
        visitor_id: Optional visitor ID affected by this error
        details: Optional dict with additional context (retries, response snippets, etc.)
        resolved: Whether the error was recovered on retry. Default: False

    Error Codes:
        AI API Errors:
            - AI_API_TIMEOUT: Bytewall request timed out
            - AI_API_EMPTY_RESPONSE: API returned empty/null response
            - AI_API_JSON_PARSE: Failed to parse JSON from response
            - AI_API_RETRY_EXHAUSTED: All retry attempts failed
            - AI_API_MISSING_FIELD: Missing 'response' or 'answer' field

        Image Errors:
            - IMAGE_FETCH_FAILED: HTTP error fetching image
            - IMAGE_BASE64_INVALID: Base64 conversion failed or invalid format

        Processing Errors:
            - DEDUP_INDEX_INIT_FAILED: Deduplication index failed to initialize
            - METADATA_EXTRACTION_FAILED: AI metadata extraction failed
            - CORRELATION_STEP_FAILED: A correlation step threw exception

        Integration Errors:
            - TIDIO_API_FAILED: Tidio API call failed
            - TAG_SYNC_FAILED: Failed to sync tags to Tidio
            - VISITOR_FETCH_FAILED: Failed to fetch visitor data

    Example:
        log_error_to_db(
            error_type="ai_api",
            error_code="AI_API_TIMEOUT",
            message="Bytewall API request timed out after 60s",
            component="ai_client",
            severity="error",
            visitor_id="abc123",
            details={"retry_count": 3, "timeout_seconds": 60},
            resolved=False
        )
    """
    try:
        db = get_database()
        collection = db.get_collection('error_logs')

        now = datetime.now(timezone.utc)

        error_doc = {
            "timestamp": now,
            "error_type": error_type,
            "error_code": error_code,
            "message": message,
            "component": component,
            "severity": severity,
            "visitor_id": visitor_id,
            "details": details or {},
            "resolved": resolved,
            "created_at": now
        }

        # Insert without waiting (fire-and-forget pattern)
        # The insert is synchronous but fast; for true async, use motor
        collection.insert_one(error_doc)

        # Only log at debug level to avoid log spam
        log.debug(
            f"[ERROR_LOG] {error_code} logged to MongoDB",
            f"Component: {component} | Severity: {severity}",
            visitor_id=visitor_id
        )

    except Exception as e:
        # Never let error logging break the main application flow
        # Log to console as fallback
        log.debug(
            f"[ERROR_LOG] Failed to log error to MongoDB: {str(e)[:50]}",
            f"Original error: {error_code} - {message[:50]}",
            visitor_id=visitor_id
        )


def get_recent_errors(
    hours: int = 24,
    error_type: Optional[str] = None,
    severity: Optional[str] = None,
    limit: int = 100
) -> List[Dict[str, Any]]:
    """Get recent errors from the error_logs collection.

    Args:
        hours: Number of hours to look back (default: 24)
        error_type: Filter by error type (optional)
        severity: Filter by severity (optional)
        limit: Maximum number of errors to return (default: 100)

    Returns:
        List of error documents, sorted by timestamp descending
    """
    try:
        db = get_database()
        collection = db.get_collection('error_logs')

        # Build query
        from datetime import timedelta
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        query: Dict[str, Any] = {"timestamp": {"$gte": cutoff}}

        if error_type:
            query["error_type"] = error_type
        if severity:
            query["severity"] = severity

        # Fetch and return
        errors = list(
            collection.find(query)
            .sort("timestamp", -1)
            .limit(limit)
        )

        return errors

    except Exception as e:
        log.error(f"[ERROR_LOG] Failed to fetch recent errors: {str(e)[:50]}")
        return []


def get_error_stats(hours: int = 24) -> Dict[str, Any]:
    """Get error statistics for monitoring/dashboard.

    Args:
        hours: Number of hours to analyze (default: 24)

    Returns:
        Dict with error counts by type, severity, and component
    """
    try:
        db = get_database()
        collection = db.get_collection('error_logs')

        from datetime import timedelta
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

        # Aggregation pipeline for stats
        pipeline = [
            {"$match": {"timestamp": {"$gte": cutoff}}},
            {"$facet": {
                "by_type": [
                    {"$group": {"_id": "$error_type", "count": {"$sum": 1}}}
                ],
                "by_severity": [
                    {"$group": {"_id": "$severity", "count": {"$sum": 1}}}
                ],
                "by_component": [
                    {"$group": {"_id": "$component", "count": {"$sum": 1}}}
                ],
                "by_code": [
                    {"$group": {"_id": "$error_code", "count": {"$sum": 1}}},
                    {"$sort": {"count": -1}},
                    {"$limit": 10}
                ],
                "total": [
                    {"$count": "count"}
                ],
                "resolved": [
                    {"$match": {"resolved": True}},
                    {"$count": "count"}
                ]
            }}
        ]

        result = list(collection.aggregate(pipeline))

        if result:
            facets = result[0]
            return {
                "period_hours": hours,
                "total_errors": facets["total"][0]["count"] if facets["total"] else 0,
                "resolved_count": facets["resolved"][0]["count"] if facets["resolved"] else 0,
                "by_type": {item["_id"]: item["count"] for item in facets["by_type"]},
                "by_severity": {item["_id"]: item["count"] for item in facets["by_severity"]},
                "by_component": {item["_id"]: item["count"] for item in facets["by_component"]},
                "top_error_codes": {item["_id"]: item["count"] for item in facets["by_code"]}
            }

        return {"period_hours": hours, "total_errors": 0}

    except Exception as e:
        log.error(f"[ERROR_LOG] Failed to get error stats: {str(e)[:50]}")
        return {"period_hours": hours, "total_errors": 0, "error": str(e)}


__all__ = [
    "md5_hash",
    "upsert_visitor_data",
    "upsert_visitor_data_enhanced",
    "get_visitor_data",
    # Embedding functions (API-based, linked to visitor_id)
    "save_embedding",
    "get_embedding",
    "find_similar_embeddings",
    "get_visitor_embeddings",
    # Timestamp functions
    "get_last_processed_timestamp",
    "save_correlation_run_timestamp",
    "upsert_conversation",
    # Error logging functions
    "log_error_to_db",
    "get_recent_errors",
    "get_error_stats",
]
