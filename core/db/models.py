"""Pydantic models for MongoDB documents.

Replaces SQLAlchemy ORM models with Pydantic models for MongoDB.
Provides type safety and validation for MongoDB documents.

Collections (5 total):
- conversations (full conversation history + raw API)
- visitor_data (visitor profiles with smart UPSERT)
- tags (tag catalog/definitions - renamed from correlation_tags)
- sources (knowledge sources)
- question_embeddings (API-based embeddings linked to visitor_id)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ============================================================================
# ANSWER MODELS (3 collections - full metadata structure)
# ============================================================================

class BaseAnswerModel(BaseModel):
    """Base model for answer documents."""

    # Primary identifiers
    id: str = Field(..., alias="_id")  # MongoDB uses _id
    timestamp: str  # ISO format

    # Visitor info
    visitor_id: Optional[str] = None
    visitor_email: Optional[str] = None
    visitor_name: Optional[str] = None

    # Q&A Content
    question: str
    answer: str
    question_hash: str  # MD5 hash

    # Response metadata
    responder: str  # 'bot', 'operator', 'joyce', 'lola'
    confidence: Optional[float] = None  # 0-1

    # Classification
    topic: Optional[List[str]] = None  # ["reCAPTCHA", "pricing"]
    category: Optional[str] = None  # "service_inquiry", "billing"
    subtopic: Optional[str] = None

    # Extraction context
    extraction_source: Optional[str] = None  # "time_window", "full_conversation"
    time_window: Optional[int] = None
    conversation_length: Optional[int] = None
    window_time_range: Optional[Dict[str, str]] = None  # {"start": "HH:MM:SS", "end": "HH:MM:SS"}

    # Timing
    time_of_day: Optional[str] = None  # "morning", "afternoon", "evening", "night"
    is_business_hours: Optional[bool] = None
    response_time_seconds: Optional[float] = None

    # Analysis (JSON objects)
    conversation_preview: Optional[List[Dict[str, Any]]] = None  # Array of recent messages
    prompt_alignment: Optional[Dict[str, Any]] = None  # {score, verdict, feedback}
    quality_assessment: Optional[Dict[str, Any]] = None  # {quality_score, quality_tier...}
    language_metadata: Optional[Dict[str, Any]] = None  # {primary_language, language_code...}
    sentiment_analysis: Optional[Dict[str, Any]] = None  # {overall_sentiment, sentiment_score...}

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


# ============================================================================
# VISITOR DATA MODEL (visitor profiles with enriched business intelligence)
# ============================================================================

class VisitorData(BaseModel):
    """Visitor profiles with enriched business intelligence."""

    # Primary & secondary keys
    visitor_id: str = Field(..., alias="_id")  # MongoDB uses _id for visitor_id
    email: Optional[str] = None

    # Basic info
    contact_id: Optional[int] = None  # Tidio contact ID
    name: Optional[str] = None
    country: Optional[str] = None  # "(IN) India"
    city: Optional[str] = None  # "Bhubaneswar"

    # JSON columns (structured data)
    email_intelligence: Optional[Dict[str, Any]] = None
    # {
    #   "domain": "extrapreneursindia.com",
    #   "is_company_email": true,
    #   "is_free_email": false,
    #   "company_name": "Extrapreneursindia",
    #   "confidence": 0.7,
    #   "company_info": null
    # }

    company_research: Optional[Dict[str, Any]] = None  # Company intelligence from AI research

    business_needs: Optional[Dict[str, Any]] = None
    # {
    #   "captcha_types": [],
    #   "use_cases": ["testing"],
    #   "tags": [{tag_name, category, confidence, match_method, count}],
    #   "target_urls": ["seatgeek.com", "ticketmaster.com"]
    # }

    profile_metadata: Optional[Dict[str, Any]] = None
    # {
    #   "update_count": 1
    # }
    # Note: Timestamps (created_at, updated_at) are at root level to avoid duplication

    # Timestamps
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


# ============================================================================
# EMBEDDINGS MODEL (API-based semantic deduplication linked to visitor_id)
# ============================================================================

class QuestionEmbedding(BaseModel):
    """Question embeddings with AI classification for dashboard analytics.

    Stores 512-dimensional embedding vectors for each unique question.
    Each embedding is linked to a visitor_id for per-visitor tracking.
    Includes AI-classified metadata for dashboard analytics.
    """

    # Primary key
    question_id: str = Field(..., alias="_id")  # UUID from Q&A pair

    # Question text (for reference)
    question: str
    question_hash: str  # MD5 hash

    # Link to visitor
    visitor_id: str  # Visitor who asked this question
    visitor_email: Optional[str] = None  # For joining with visitor_data

    # Embedding vector (512 dimensions for text-embedding-3-small-512)
    embedding: List[float]  # 512-dim vector
    embedding_model: str = "text-embedding-3-small-512"

    # AI Classification (via Bytewall API)
    topic: Optional[str] = None  # pricing, support, technical, billing, captcha, general
    intent: Optional[str] = None  # purchase, information, complaint, help
    sentiment: Optional[str] = None  # positive, neutral, negative
    language_code: Optional[str] = None  # ISO language code (en, es, fr, etc.)

    # Response Tracking
    responder: Optional[str] = None  # bot, operator, joyce, lola
    answer_confidence: Optional[float] = None  # Bot's confidence (0-1)

    # Business Context
    captcha_mentioned: Optional[List[str]] = None  # Captcha types mentioned in question

    # Semantic Clustering
    similar_questions: Optional[List[Dict[str, Any]]] = Field(default_factory=list)
    # Array of similar questions with full data + similarity_score
    # Each entry: {question, embedding, visitor_id, topic, intent, sentiment,
    #              responder, timestamp, similarity_score, ...}

    # Timestamps
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


__all__ = [
    "VisitorData",
    "QuestionEmbedding",
]
