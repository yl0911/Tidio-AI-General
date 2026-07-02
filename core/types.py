"""Core type definitions and dataclasses for AI Bot General.

This module provides type-safe data structures used throughout the application.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Any


# ============================================================================
# Enums
# ============================================================================

class GracePeriodType(Enum):
    """Types of grace periods."""
    OPERATOR = "operator"  # Operator responded - 15 min grace
    TRANSFER = "transfer"  # Bot transferred - 5 min grace
    PRECHAT = "prechat"    # Pre-Chat active - wait for "CAP-AI start now!" trigger


class CorrelationType(Enum):
    """Types of correlation analysis."""
    BOT_RESPONSE = "bot_response"
    TRANSFER = "transfer"
    OPERATOR_CONVERSATION = "operator_conversation"


class MessageType(Enum):
    """Message sender types."""
    VISITOR = "visitor"
    OPERATOR = "operator"
    BOT = "bot"
    SYSTEM = "system"


# ============================================================================
# Grace Period
# ============================================================================

@dataclass
class GracePeriod:
    """Represents an active grace period for a visitor."""
    visitor_id: str
    expiry_timestamp: float
    grace_type: GracePeriodType
    started_at: float = field(default_factory=time.time)

    @property
    def remaining_seconds(self) -> int:
        """Get remaining seconds in grace period."""
        return max(0, int(self.expiry_timestamp - time.time()))

    @property
    def remaining_minutes(self) -> int:
        """Get remaining minutes in grace period."""
        return self.remaining_seconds // 60

    @property
    def is_expired(self) -> bool:
        """Check if grace period has expired."""
        return time.time() >= self.expiry_timestamp

    @property
    def seconds_since_expiry(self) -> int:
        """Get seconds since expiry (0 if not expired)."""
        if not self.is_expired:
            return 0
        return int(time.time() - self.expiry_timestamp)


@dataclass
class OperatorMessage:
    """Represents a message during grace period for correlation."""
    timestamp: float
    message_type: MessageType
    message: str
    operator_id: Optional[int] = None
    operator_name: Optional[str] = None


# ============================================================================
# Q&A Pairs and Correlation
# ============================================================================

@dataclass
class QAPair:
    """Question-answer pair extracted from conversation."""
    question: str
    answer: str
    responder: str  # "bot" or "operator"
    confidence: Optional[float] = None
    time_window: Optional[int] = None  # Which time window this came from
    window_start: Optional[float] = None
    window_end: Optional[float] = None


@dataclass
class LanguageMetadata:
    """Language detection metadata."""
    primary_language: str
    language_code: str
    confidence: float
    is_code_switching: bool = False
    translation_needed: bool = False
    multilingual_support_available: bool = True
    language_quality: str = "fluent"  # fluent, intermediate, broken


@dataclass
class TopicMetadata:
    """Topic classification metadata."""
    topics: List[str]
    category: str
    subtopic: str


@dataclass
class QualityAssessment:
    """Question quality scoring."""
    quality_score: int  # 0-10
    quality_tier: str  # low, medium, high
    clarity_score: int
    specificity_score: int
    training_value_score: int
    is_spam: bool
    is_greeting_only: bool
    reasoning: str


@dataclass
class EnrichedQAPair(QAPair):
    """Q&A pair with full metadata enrichment."""
    id: str = ""
    timestamp: str = ""
    visitor_id: str = ""
    visitor_email: str = "unknown"
    visitor_name: str = "Anonymous"

    # Metadata
    language_metadata: Optional[LanguageMetadata] = None
    topic_metadata: Optional[TopicMetadata] = None
    quality_assessment: Optional[QualityAssessment] = None
    tags: List[Dict[str, Any]] = field(default_factory=list)  # Full tag objects with section_mapping

    # Context
    extraction_source: str = "time_window"
    conversation_length: int = 0
    time_of_day: str = ""
    is_business_hours: bool = False
    response_time_seconds: Optional[float] = None
    conversation_preview: List[str] = field(default_factory=list)
    message_number: int = 0  # Position in conversation

    # Visitor Context
    is_returning_visitor: bool = False
    previous_conversations: int = 0

    # Performance Metrics
    ai_processing_time: Optional[float] = None
    was_cached: bool = False

    # Deduplication Checks
    deduplication_checks: Dict[str, bool] = field(default_factory=dict)  # Which checks were performed

    # Transfer Info (for operator responses)
    was_transferred: bool = False
    transferred_from: Optional[str] = None
    transferred_to: Optional[str] = None
    transfer_reason: Optional[str] = None
    bot_confidence_before_transfer: Optional[float] = None

    # Business Context
    day_of_week: str = ""
    timezone: str = ""


# ============================================================================
# Deduplication
# ============================================================================

@dataclass
class DuplicateCheckResult:
    """Result of duplicate checking."""
    is_duplicate: bool
    matched_id: Optional[str] = None
    matched_question_text: Optional[str] = None
    similarity_score: Optional[float] = None
    reasoning: Optional[str] = None
    detection_tier: Optional[str] = None  # "exact", "fuzzy", "visitor", "embedding"


# ============================================================================
# AI Responses
# ============================================================================

@dataclass
class AIResponse:
    """Response from AI service."""
    answer: str
    confidence: float
    transfer_required: bool
    reasoning: Optional[str] = None


@dataclass
class CacheEntry:
    """Cache entry for AI responses or metadata."""
    key: str
    value: Any
    timestamp: float
    ttl_seconds: int

    @property
    def is_expired(self) -> bool:
        """Check if cache entry has expired."""
        return time.time() > (self.timestamp + self.ttl_seconds)


# ============================================================================
# WebSocket Messages
# ============================================================================

@dataclass
class WebSocketMessage:
    """Parsed WebSocket message."""
    event_type: str
    data: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)


@dataclass
class VisitorMessage:
    """Visitor message with metadata."""
    visitor_id: str
    message_id: str
    message_text: str
    timestamp: float
    conversation_id: str
    visitor_name: str = "Anonymous"
    visitor_email: str = "unknown"


# ============================================================================
# Configuration Types
# ============================================================================

@dataclass
class MessagingConfig:
    """Messaging configuration."""
    delay_seconds: int = 20
    batch_enabled: bool = True
    typing_indicator: bool = True
    max_batch_size: int = 10


@dataclass
class GracePeriodConfig:
    """Grace period configuration."""
    enabled: bool = True
    operator_duration_minutes: int = 15  # Called 'initial_duration_minutes' in old system
    transfer_in_hours_minutes: int = 15  # Grace period when bot transfers during business hours
    transfer_out_hours_minutes: int = 600  # Grace period when bot transfers outside business hours (10 hours)
    prechat_enabled: bool = False  # Enable Pre-Chat workflow detection
    prechat_timeout_seconds: int = 30  # Timeout if botAppStopped never arrives
    extension_minutes: int = 3
    monitor_interval_seconds: int = 60
    cleanup_after_hours: float = 1.0
    analyze_on_expiry: bool = True


@dataclass
class CorrelationConfig:
    """Correlation system configuration."""
    enabled: bool = True
    idle_timeout_minutes: int = 5
    embeddings_enabled: bool = True
    embedding_threshold: float = 0.90
    parallel_enrichment: bool = True
    cache_enabled: bool = True
    cache_ttl_hours: int = 24

    # Step-by-step enable/disable for debugging
    steps: Dict[str, bool] = field(default_factory=lambda: {
        "extraction": True,
        "deduplication": True,
        "quality_assessment": True,
        "metadata_extraction": True,
        "validation": True,
        "enrichment": True,
        "profile_update": True,
        "tag_management": True,
        "cross_reference": True,
        "database_save": True,
    })

    # Debug Mode Configuration (saves detailed JSON payloads for each correlation step)
    debug_mode: bool = False
    debug_payload_path: str = "data/debug/correlation"
    log_api_responses: bool = False

    # Debug step control (granular debugging - enable/disable debug for specific steps)
    debug_steps: Dict[str, bool] = field(default_factory=lambda: {
        "extraction": False,
        "deduplication": False,
        "quality_assessment": False,
        "metadata_extraction": False,
        "validation": False,
        "enrichment": False,
        "profile_update": False,
        "tag_management": False,
        "cross_reference": False,
        "database_save": False,
    })


@dataclass
class AIConfig:
    """AI service configuration."""
    api_url: str
    api_key: str
    timeout_seconds: int = 30
    max_retries: int = 3  # For client errors (400, 401, 403)
    cache_enabled: bool = True
    cache_ttl_hours: int = 24
    batch_size: int = 5
    retry_delays: List[int] = field(default_factory=lambda: [5, 10, 30])  # Progressive retry delays in seconds

    # Retry behavior for different error types
    max_server_error_retries: int = 10  # For 500/502/503/timeout errors
    rate_limit_max_delay: int = 60  # Max backoff seconds for 429 errors (retries indefinitely)

    # Semantic cache settings
    semantic_cache_enabled: bool = True
    semantic_threshold: float = 0.90
    embedding_model: str = "all-mpnet-base-v2"


@dataclass
class DeduplicationConfig:
    """Deduplication configuration."""
    fuzzy_threshold: float = 0.78
    per_visitor_threshold: float = 0.75
    embedding_threshold: float = 0.90
    per_visitor_max_questions: int = 10


@dataclass
class ConcurrencyConfig:
    """Concurrency limits configuration."""
    max_bot_processing: int = 5
    max_correlation_processing: int = 5
    # AI Worker Pool slots (total = chat + correlation)
    worker_pool_chat_slots: int = 4
    worker_pool_correlation_slots: int = 2


@dataclass
class CorrelationQueueConfig:
    """Correlation queue configuration.

    The queue processes correlation jobs one at a time to ensure
    chat responses always have priority over background correlation.
    """
    enabled: bool = True
    delay_between_items: int = 30  # Seconds to wait between processing jobs
    max_queue_size: int = 100  # Maximum jobs in queue (LRU eviction if exceeded)


@dataclass
class StartupConfig:
    """Startup processing configuration."""
    enabled: bool = False
    mode: str = "display"  # "display" or "answer"
    max_to_process: int = 150
    bypass_business_hours: bool = True


# ============================================================================
# Auto-Learning Types
# ============================================================================

@dataclass
class TagMatch:
    """Tag matching result with optional subtopics."""
    tag_name: str
    tag_id: str
    confidence: float
    match_method: str  # "keyword", "semantic", "manual"
    keywords_matched: List[str] = field(default_factory=list)
    subtopics_matched: List[str] = field(default_factory=list)
    section_mapping: Optional[int] = None  # Maps to prompt.md section (0-22)


@dataclass
class TagDefinition:
    """Tag definition loaded from Correlation Tags.json with optional hierarchical subtopics."""
    tag_id: str
    tag_name: str
    keywords: List[str]
    category: str
    priority: int  # 1-5, where 5 is highest
    subtopics: Optional[List[Dict[str, Any]]] = None
    section_mapping: Optional[int] = None  # Maps to prompt.md section (0-22)
    description: Optional[str] = None


@dataclass
class EvidenceItem:
    """Supporting evidence for a knowledge suggestion."""
    timestamp: str
    visitor_id: str
    visitor_name: str
    question: str
    bot_answer: str
    bot_confidence: float
    human_answer: str
    human_operator: str
    customer_satisfaction: Optional[float] = None
    conversation_preview: List[str] = field(default_factory=list)


@dataclass
class KnowledgeSuggestion:
    """Auto-generated knowledge addition suggestion."""
    id: str
    timestamp: str
    knowledge_text: str
    suggested_section: int  # 0-22 or -1 for new section
    suggested_section_name: str
    confidence_score: float  # 0-1 composite score
    tags: List[str]
    frequency: int  # Number of times this gap appeared
    quality_score: float  # 0-10
    training_value: float  # 0-10
    evidence: List[EvidenceItem]
    duplicate_check: DuplicateCheckResult
    status: str  # "pending", "approved", "rejected", "edited"
    admin_notes: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    reviewed_at: Optional[float] = None
    reviewed_by: Optional[str] = None


@dataclass
class SectionPlacement:
    """Suggested section placement for knowledge."""
    section_id: int
    section_name: str
    confidence: float  # 0-1
    reasoning: str
    tag_match_score: float
    topic_match_score: float


@dataclass
class PromptInjectionResult:
    """Result of prompt.md injection."""
    success: bool
    backup_path: Optional[str] = None
    injection_location: Optional[str] = None  # "SECTION 7, line 453"
    error_message: Optional[str] = None
    validation_passed: bool = True
    changes_logged: bool = False


# ============================================================================
# Visitor Intelligence Types
# ============================================================================

@dataclass
class CompanyInfo:
    """Company research information from AI web search."""
    official_name: str
    description: str
    industry: str
    business_type: str  # B2B, B2C, SaaS, etc.
    size: str  # Small, Mid-size, Large, Enterprise
    location: str
    website: str
    relevance_to_captcha: str
    potential_use_case: str
    is_verified: bool
    confidence: float  # 0.0-1.0


@dataclass
class EmailIntelligence:
    """Email domain analysis with optional company research."""
    domain: str
    is_company_email: bool
    is_free_email: bool
    company_name: Optional[str] = None
    confidence: float = 0.0
    company_info: Optional[CompanyInfo] = None


@dataclass
class CaptchaNeed:
    """Detected captcha type requirement with volume per type."""
    type: str  # recaptcha_v2, recaptcha_v3, hcaptcha, etc.
    mentions: int
    first_mentioned: str
    last_mentioned: str
    # Volume requirements per captcha type
    estimated_monthly_volume: Optional[int] = None
    volume_mentions: List[str] = field(default_factory=list)
    volume_confidence: float = 0.0


@dataclass
class BusinessNeeds:
    """Business requirements extracted from conversation."""
    captcha_types: List[CaptchaNeed] = field(default_factory=list)
    use_cases: List[str] = field(default_factory=list)


@dataclass
class VisitorProfile:
    """Complete visitor profile with intelligence."""
    visitor_id: str
    contact_id: Optional[int] = None
    email: str = "unknown"
    name: str = "Anonymous"
    country: str = "unknown"
    city: str = "unknown"

    # Intelligence
    email_intelligence: Optional[EmailIntelligence] = None
    business_needs: Optional[BusinessNeeds] = None


@dataclass
class MessageGroupingConfig:
    """Message grouping configuration."""
    enabled: bool = True
    max_gap_seconds: int = 3


@dataclass
class AIQuestionCleaningConfig:
    """AI question cleaning configuration."""
    enabled: bool = True
    skip_if_clean: bool = True
    cache_enabled: bool = True


@dataclass
class CompanyResearchConfig:
    """Company research configuration."""
    enabled: bool = True
    use_web_search: bool = True
    skip_for_free_emails: bool = True
    cache_ttl_days: int = 30
    timeout_seconds: int = 10


@dataclass
class VisitorEnrichmentConfig:
    """Visitor enrichment configuration."""
    enabled: bool = True
    api_url: str = ""
    project_public_key: str = ""
    cache_ttl_hours: int = 24
    company_research: CompanyResearchConfig = field(default_factory=CompanyResearchConfig)


# ============================================================================
# New General Configuration Types
# ============================================================================

@dataclass
class ConnectorConfig:
    """Connector configuration."""
    name: str = "demo"
    config: Dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMProviderConfig:
    """LLM provider configuration."""
    provider: str = "openai"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    base_url: str = ""
    timeout_seconds: int = 60
    max_retries: int = 3
    temperature: float = 0.7
    max_tokens: int = 4096


@dataclass
class EmbeddingProviderConfig:
    """Embedding provider configuration."""
    provider: str = "openai"
    api_key: str = ""
    model: str = "text-embedding-3-small"
    dimensions: int = 512
    model_name: str = ""  # For local sentence-transformers


@dataclass
class AdminPanelConfig:
    """Admin panel configuration."""
    enabled: bool = True
    host: str = "0.0.0.0"
    port: int = 5000
    secret_key: str = "change-me"


__all__ = [
    # Enums
    "GracePeriodType",
    "CorrelationType",
    "MessageType",

    # Grace Period
    "GracePeriod",
    "OperatorMessage",

    # Q&A and Correlation
    "QAPair",
    "LanguageMetadata",
    "TopicMetadata",
    "QualityAssessment",
    "EnrichedQAPair",

    # Deduplication
    "DuplicateCheckResult",

    # AI
    "AIResponse",
    "CacheEntry",

    # WebSocket
    "WebSocketMessage",
    "VisitorMessage",

    # Configuration
    "MessagingConfig",
    "GracePeriodConfig",
    "CorrelationConfig",
    "AIConfig",
    "DeduplicationConfig",
    "ConcurrencyConfig",
    "CorrelationQueueConfig",
    "StartupConfig",
    "MessageGroupingConfig",
    "AIQuestionCleaningConfig",
    "CompanyResearchConfig",
    "VisitorEnrichmentConfig",
    "ConnectorConfig",
    "LLMProviderConfig",
    "EmbeddingProviderConfig",
    "AdminPanelConfig",

    # Auto-Learning
    "TagMatch",
    "TagDefinition",
    "EvidenceItem",
    "KnowledgeSuggestion",
    "SectionPlacement",
    "PromptInjectionResult",

    # Visitor Intelligence
    "CompanyInfo",
    "EmailIntelligence",
    "CaptchaNeed",
    "BusinessNeeds",
    "VisitorProfile",
]
