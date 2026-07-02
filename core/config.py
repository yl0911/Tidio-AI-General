"""Configuration management - loads config.yaml with type safety.

Uses PyYAML for all configuration including credentials (no .env needed).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, List, Dict, Any
from datetime import datetime

import yaml
import pytz

from .types import (
    MessagingConfig,
    GracePeriodConfig,
    CorrelationConfig,
    AIConfig,
    DeduplicationConfig,
    ConcurrencyConfig,
    StartupConfig,
    MessageGroupingConfig,
    AIQuestionCleaningConfig,
    CompanyResearchConfig,
    VisitorEnrichmentConfig,
    ConnectorConfig,
    LLMProviderConfig,
    EmbeddingProviderConfig,
    AdminPanelConfig,
)


class Credentials:
    """Credentials loaded from config.yaml."""

    def __init__(self, creds_dict: dict):
        """Initialize credentials from dictionary.

        Args:
            creds_dict: Credentials dictionary from YAML
        """
        # MongoDB Connection
        self.mongo_uri: Optional[str] = creds_dict.get("mongo_uri")

        # AI Service
        self.ai_api_url: str = creds_dict.get("ai_api_url", "")
        self.ai_api_key: str = creds_dict.get("ai_api_key", "")

        # Operator IDs
        self.operator_bot_id: int = int(creds_dict.get("operator_bot_id", 0))

        # WebSocket
        self.websocket_auth_token: str = creds_dict.get("websocket_auth_token", "")
        self.websocket_private_key: str = creds_dict.get("websocket_private_key", "")

        # Connector-specific credentials (generic dict for any connector)
        self.connector_credentials: Dict[str, Any] = creds_dict.get("connector_credentials", {})


class Config:
    """Main configuration class loaded from YAML config."""

    def __init__(self, config_path: str = "config.yaml"):
        """Load configuration from config.yaml.

        Args:
            config_path: Path to YAML configuration file
        """
        # Load YAML configuration
        self._config_path = Path(config_path)
        self._yaml_config = self._load_yaml()

        # Load credentials from YAML
        creds_dict = self._yaml_config.get("credentials", {})
        self.env = Credentials(creds_dict)

        # Build typed configuration objects
        self.messaging = self._build_messaging_config()
        self.grace_period = self._build_grace_period_config()
        self.correlation = self._build_correlation_config()
        self.ai = self._build_ai_config()
        self.deduplication = self._build_deduplication_config()
        self.concurrency = self._build_concurrency_config()
        self.startup = self._build_startup_config()
        self.visitor_enrichment = self._build_visitor_enrichment_config()

        # New configuration sections
        self.llm = self._build_llm_config()
        self.embeddings = self._build_embeddings_config()
        self.connector = self._build_connector_config()
        self.admin_panel = self._build_admin_panel_config()
        self.database = self._build_database_config()

        # Load other settings
        self.business_hours = self._yaml_config.get("business_hours", {})
        self.testing = self._yaml_config.get("testing", {})
        self.logging_config = self._yaml_config.get("logging", {})
        self.debug = self._yaml_config.get("debug", {})

        # Load new configuration sections with validation
        self.memory_management = self._build_memory_management_config()
        self.message_limits = self._build_message_limits_config()
        self.ai_tokens = self._build_ai_tokens_config()
        self.debug_cleanup = self._build_debug_cleanup_config()
        self.api = self._build_api_config()
        self.ai_worker_pool = self._build_ai_worker_pool_config()

        # Prompt management
        self.prompt = self._yaml_config.get("prompt", {})

    def _load_yaml(self) -> dict:
        """Load YAML configuration file."""
        if not self._config_path.exists():
            print(f"Warning: Config file not found: {self._config_path}")
            return {}

        try:
            with open(self._config_path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            print(f"Error loading config: {e}")
            return {}

    def _build_messaging_config(self) -> MessagingConfig:
        """Build messaging configuration."""
        cfg = self._yaml_config.get("messaging", {})
        return MessagingConfig(
            delay_seconds=cfg.get("delay_seconds", 20),
            batch_enabled=cfg.get("batch_enabled", True),
            typing_indicator=cfg.get("typing_indicator", True),
            max_batch_size=cfg.get("max_batch_size", 10),
        )

    def _build_grace_period_config(self) -> GracePeriodConfig:
        """Build grace period configuration."""
        cfg = self._yaml_config.get("grace_period", {})
        return GracePeriodConfig(
            enabled=cfg.get("enabled", True),
            operator_duration_minutes=cfg.get("operator_duration_minutes", 15),
            transfer_in_hours_minutes=cfg.get("transfer_in_hours_minutes", 15),
            transfer_out_hours_minutes=cfg.get("transfer_out_hours_minutes", 600),
            prechat_enabled=cfg.get("prechat_enabled", False),
            prechat_timeout_seconds=cfg.get("prechat_timeout_seconds", 30),
            extension_minutes=cfg.get("extension_minutes", 3),
            monitor_interval_seconds=cfg.get("monitor_interval_seconds", 60),
            cleanup_after_hours=cfg.get("cleanup_after_hours", 1.0),
            analyze_on_expiry=cfg.get("analyze_on_expiry", True),
        )

    def _build_correlation_config(self) -> CorrelationConfig:
        """Build correlation configuration."""
        cfg = self._yaml_config.get("correlation", {})

        # Build message grouping config
        grouping_cfg = cfg.get("message_grouping", {})
        message_grouping = MessageGroupingConfig(
            enabled=grouping_cfg.get("enabled", True),
            max_gap_seconds=grouping_cfg.get("max_gap_seconds", 3),
        )

        # Build AI question cleaning config
        cleaning_cfg = cfg.get("ai_question_cleaning", {})
        ai_question_cleaning = AIQuestionCleaningConfig(
            enabled=cleaning_cfg.get("enabled", True),
            skip_if_clean=cleaning_cfg.get("skip_if_clean", True),
            cache_enabled=cleaning_cfg.get("cache_enabled", True),
        )

        # Build step enable/disable config
        steps_cfg = cfg.get("steps", {})
        steps = {
            "extraction": steps_cfg.get("extraction", True),
            "deduplication": steps_cfg.get("deduplication", True),
            "quality_assessment": steps_cfg.get("quality_assessment", True),
            "metadata_extraction": steps_cfg.get("metadata_extraction", True),
            "validation": steps_cfg.get("validation", True),
            "enrichment": steps_cfg.get("enrichment", True),
            "profile_update": steps_cfg.get("profile_update", True),
            "tag_management": steps_cfg.get("tag_management", True),
            "cross_reference": steps_cfg.get("cross_reference", True),
            "database_save": steps_cfg.get("database_save", True),
        }

        # Build debug steps config
        debug_steps_cfg = cfg.get("debug_steps", {})
        debug_steps = {key: debug_steps_cfg.get(key, False) for key in [
            "message_filtering", "extraction", "deduplication", "quality_assessment",
            "metadata_extraction", "validation", "enrichment",
            "visitor_intelligence", "profile_update", "tag_management", "tag_sync",
            "cross_reference", "database_save"
        ]}

        correlation_config = CorrelationConfig(
            enabled=cfg.get("enabled", True),
            idle_timeout_minutes=cfg.get("idle_timeout_minutes", 5),
            embeddings_enabled=cfg.get("embeddings_enabled", True),
            embedding_threshold=cfg.get("embedding_threshold", 0.90),
            parallel_enrichment=cfg.get("parallel_enrichment", True),
            cache_enabled=cfg.get("cache_enabled", True),
            cache_ttl_hours=cfg.get("cache_ttl_hours", 24),
            steps=steps,
            debug_mode=cfg.get("debug_mode", False),
            debug_payload_path=cfg.get("debug_payload_path", "data/debug/correlation"),
            log_api_responses=cfg.get("log_api_responses", False),
            debug_steps=debug_steps,
        )

        # Add new configs as attributes
        correlation_config.message_grouping = message_grouping
        correlation_config.ai_question_cleaning = ai_question_cleaning

        return correlation_config

    def _build_ai_config(self) -> AIConfig:
        """Build AI service configuration."""
        cfg = self._yaml_config.get("ai", {})
        return AIConfig(
            api_url=self.env.ai_api_url,
            api_key=self.env.ai_api_key,
            timeout_seconds=cfg.get("timeout_seconds", 30),
            max_retries=cfg.get("max_retries", 3),
            cache_enabled=cfg.get("cache_enabled", True),
            cache_ttl_hours=cfg.get("cache_ttl_hours", 24),
            batch_size=cfg.get("batch_size", 5),
            retry_delays=cfg.get("retry_delays", [5, 10, 30]),
            max_server_error_retries=cfg.get("max_server_error_retries", 10),
            rate_limit_max_delay=cfg.get("rate_limit_max_delay", 60),
            semantic_cache_enabled=cfg.get("semantic_cache_enabled", True),
            semantic_threshold=cfg.get("semantic_threshold", 0.90),
            embedding_model=cfg.get("embedding_model", "all-mpnet-base-v2"),
        )

    def _build_deduplication_config(self) -> DeduplicationConfig:
        """Build deduplication configuration."""
        cfg = self._yaml_config.get("deduplication", {})
        return DeduplicationConfig(
            fuzzy_threshold=cfg.get("fuzzy_threshold", 0.78),
            per_visitor_threshold=cfg.get("per_visitor_threshold", 0.75),
            embedding_threshold=cfg.get("embedding_threshold", 0.90),
            per_visitor_max_questions=cfg.get("per_visitor_max_questions", 10),
        )

    def _build_concurrency_config(self) -> ConcurrencyConfig:
        """Build concurrency configuration."""
        cfg = self._yaml_config.get("concurrency", {})
        return ConcurrencyConfig(
            max_bot_processing=cfg.get("max_bot_processing", 5),
            max_correlation_processing=cfg.get("max_correlation_processing", 5),
            worker_pool_chat_slots=cfg.get("worker_pool_chat_slots", 4),
            worker_pool_correlation_slots=cfg.get("worker_pool_correlation_slots", 2),
        )

    def _build_startup_config(self) -> StartupConfig:
        """Build startup processing configuration."""
        cfg = self._yaml_config.get("startup", {})
        return StartupConfig(
            enabled=cfg.get("enabled", False),
            mode=cfg.get("mode", "display"),
            max_to_process=cfg.get("max_to_process", 150),
            bypass_business_hours=cfg.get("bypass_business_hours", True),
        )

    def _build_visitor_enrichment_config(self) -> VisitorEnrichmentConfig:
        """Build visitor enrichment configuration."""
        cfg = self._yaml_config.get("visitor_enrichment", {})

        # Build company research config
        research_cfg = cfg.get("company_research", {})
        company_research = CompanyResearchConfig(
            enabled=research_cfg.get("enabled", True),
            use_web_search=research_cfg.get("use_web_search", True),
            skip_for_free_emails=research_cfg.get("skip_for_free_emails", True),
            cache_ttl_days=research_cfg.get("cache_ttl_days", 30),
            timeout_seconds=research_cfg.get("timeout_seconds", 10),
        )

        return VisitorEnrichmentConfig(
            enabled=cfg.get("enabled", True),
            api_url=cfg.get("api_url", ""),
            project_public_key=self.env.connector_credentials.get("public_key", ""),
            cache_ttl_hours=cfg.get("cache_ttl_hours", 24),
            company_research=company_research,
        )

    def _build_llm_config(self) -> LLMProviderConfig:
        """Build LLM provider configuration from llm section."""
        cfg = self._yaml_config.get("llm", {})
        llm_config = cfg.get("config", {})
        return LLMProviderConfig(
            provider=cfg.get("provider", "openai"),
            api_key=llm_config.get("api_key", ""),
            model=llm_config.get("model", "gpt-4o-mini"),
            base_url=llm_config.get("base_url", ""),
            timeout_seconds=llm_config.get("timeout_seconds", 60),
            max_retries=llm_config.get("max_retries", 3),
            temperature=llm_config.get("temperature", 0.7),
            max_tokens=llm_config.get("max_tokens", 4096),
        )

    def _build_embeddings_config(self) -> EmbeddingProviderConfig:
        """Build embedding provider configuration from embeddings section."""
        cfg = self._yaml_config.get("embeddings", {})
        emb_config = cfg.get("config", {})
        return EmbeddingProviderConfig(
            provider=cfg.get("provider", "openai"),
            api_key=emb_config.get("api_key", ""),
            model=emb_config.get("model", "text-embedding-3-small"),
            dimensions=emb_config.get("dimensions", 512),
            model_name=emb_config.get("model_name", ""),
        )

    def _build_connector_config(self) -> ConnectorConfig:
        """Build connector configuration from connector section."""
        cfg = self._yaml_config.get("connector", {})
        return ConnectorConfig(
            name=cfg.get("name", "demo"),
            config=cfg.get("config", {}),
        )

    def _build_admin_panel_config(self) -> AdminPanelConfig:
        """Build admin panel configuration from admin_panel section."""
        cfg = self._yaml_config.get("admin_panel", {})
        return AdminPanelConfig(
            enabled=cfg.get("enabled", True),
            host=cfg.get("host", "0.0.0.0"),
            port=cfg.get("port", 5000),
            secret_key=cfg.get("secret_key", "change-me"),
        )

    def _build_database_config(self) -> dict:
        """Build database configuration from database section."""
        cfg = self._yaml_config.get("database", {})
        return {
            "uri": cfg.get("uri", "mongodb://localhost:27017"),
            "database_name": cfg.get("database_name", "ai_bot"),
        }

    def _build_memory_management_config(self) -> dict:
        """Build memory management configuration with validation."""
        cfg = self._yaml_config.get("memory_management", {})

        # Validate RAM thresholds
        warning_mb = cfg.get("warning_threshold_mb", 800)
        critical_mb = cfg.get("critical_threshold_mb", 1200)
        growth_percent = cfg.get("growth_threshold_percent", 10)

        if warning_mb < 100 or warning_mb > 10000:
            print(f"Warning: RAM warning threshold {warning_mb}MB is unusual (expected 100-10000MB)")
        if critical_mb < warning_mb:
            print(f"Error: Critical threshold {critical_mb}MB must be >= warning threshold {warning_mb}MB")
            critical_mb = warning_mb + 400
        if growth_percent < 1 or growth_percent > 100:
            print(f"Warning: Growth threshold {growth_percent}% is unusual (expected 1-100%)")

        # Validate dictionary limits
        limits = {
            "warning_threshold_mb": warning_mb,
            "critical_threshold_mb": critical_mb,
            "growth_threshold_percent": growth_percent,
            "max_logged_pair_hashes": max(100, min(100000, cfg.get("max_logged_pair_hashes", 10000))),
            "max_visitor_locks": max(50, min(5000, cfg.get("max_visitor_locks", 500))),
            "max_visitor_data_cache": max(100, min(10000, cfg.get("max_visitor_data_cache", 1000))),
            "max_grace_periods": max(100, min(10000, cfg.get("max_grace_periods", 1000))),
            "max_transferred_conversations": max(50, min(5000, cfg.get("max_transferred_conversations", 500))),
            "max_active_timers": max(100, min(10000, cfg.get("max_active_timers", 1000))),
            "max_last_processed_timestamps": max(500, min(50000, cfg.get("max_last_processed_timestamps", 5000))),
            "max_typing_log_cooldown": max(100, min(10000, cfg.get("max_typing_log_cooldown", 1000))),
            "max_typing_sessions": max(100, min(10000, cfg.get("max_typing_sessions", 1000))),
        }

        return limits

    def _build_message_limits_config(self) -> dict:
        """Build message limits configuration with validation."""
        cfg = self._yaml_config.get("message_limits", {})

        lookback = cfg.get("max_lookback_seconds", 180)
        if lookback < 30 or lookback > 3600:
            print(f"Warning: Lookback {lookback}s is unusual (expected 30-3600 seconds)")

        limits = {
            "max_lookback_seconds": max(30, min(3600, lookback)),
            "max_message_length": max(100, min(50000, cfg.get("max_message_length", 5000))),
            "min_question_length": max(1, min(100, cfg.get("min_question_length", 5))),
            "min_answer_length": max(1, min(100, cfg.get("min_answer_length", 10))),
            "max_question_length": max(50, min(5000, cfg.get("max_question_length", 500))),
            "max_answer_length": max(100, min(50000, cfg.get("max_answer_length", 5000))),
        }

        return limits

    def _build_ai_tokens_config(self) -> dict:
        """Build AI token configuration with validation."""
        cfg = self._yaml_config.get("ai_tokens", {})

        token_limit = cfg.get("gpt4_token_limit", 64000)
        target_tokens = cfg.get("gpt4_target_tokens", 58000)
        buffer = cfg.get("token_safety_buffer", 6000)

        # Validate token settings
        if token_limit < 1000 or token_limit > 128000:
            print(f"Warning: Token limit {token_limit} is unusual (expected 1000-128000)")
            token_limit = 64000

        if target_tokens >= token_limit:
            print(f"Error: Target tokens {target_tokens} must be < limit {token_limit}")
            target_tokens = token_limit - buffer

        if buffer < 1000 or buffer > token_limit // 2:
            print(f"Warning: Token buffer {buffer} is unusual (expected 1000-{token_limit//2})")

        return {
            "gpt4_token_limit": token_limit,
            "gpt4_target_tokens": target_tokens,
            "token_safety_buffer": buffer,
        }

    def _build_debug_cleanup_config(self) -> dict:
        """Build debug cleanup configuration with validation."""
        cfg = self._yaml_config.get("debug_cleanup", {})

        return {
            "enabled": cfg.get("enabled", True),
            "max_age_hours": max(1, min(720, cfg.get("max_age_hours", 24))),
            "max_files_per_dir": max(10, min(10000, cfg.get("max_files_per_dir", 1000))),
        }

    def _build_api_config(self) -> dict:
        """Build API configuration with validation."""
        cfg = self._yaml_config.get("api", {})

        timeout = cfg.get("timeout_seconds", 15)
        request_timeout = cfg.get("request_timeout_seconds", 20)
        max_retries = cfg.get("max_retries", 2)

        # Validate timeouts
        if timeout < 1 or timeout > 300:
            print(f"Warning: API timeout {timeout}s is unusual (expected 1-300 seconds)")
            timeout = 15

        if request_timeout <= timeout:
            print(f"Error: Request timeout {request_timeout}s must be > timeout {timeout}s")
            request_timeout = timeout + 5

        return {
            "timeout_seconds": timeout,
            "request_timeout_seconds": request_timeout,
            "max_retries": max(0, min(10, max_retries)),
        }

    def _build_ai_worker_pool_config(self) -> dict:
        """Build AI worker pool configuration with validation."""
        cfg = self._yaml_config.get("ai_worker_pool", {})

        total_slots = cfg.get("total_slots", 6)
        chat_slots = cfg.get("chat_slots", 4)
        correlation_slots = cfg.get("correlation_slots", 2)
        reasoning_effort = cfg.get("reasoning_effort", "high")

        # Validate slot allocation
        if chat_slots + correlation_slots != total_slots:
            print(f"Warning: chat_slots ({chat_slots}) + correlation_slots ({correlation_slots}) != total_slots ({total_slots})")
            if chat_slots + correlation_slots > total_slots:
                correlation_slots = total_slots - chat_slots
                if correlation_slots < 1:
                    correlation_slots = 1
                    chat_slots = total_slots - 1
                print(f"Adjusted to: chat_slots={chat_slots}, correlation_slots={correlation_slots}")

        # Validate reasoning effort
        valid_efforts = ["low", "medium", "high"]
        if reasoning_effort not in valid_efforts:
            print(f"Warning: reasoning_effort \'{reasoning_effort}\' invalid, using \'high\'")
            reasoning_effort = "high"

        return {
            "total_slots": total_slots,
            "chat_slots": chat_slots,
            "correlation_slots": correlation_slots,
            "reasoning_effort": reasoning_effort,
        }

    def is_testing_mode(self) -> bool:
        """Check if testing mode is enabled."""
        return self.testing.get("enabled", False)

    def get_test_visitor_ids(self) -> List[str]:
        """Get test visitor IDs."""
        return self.testing.get("test_visitor_ids", [])

    def get_test_emails(self) -> List[str]:
        """Get test emails."""
        return self.testing.get("test_emails", [])

    def is_business_hours_enabled(self) -> bool:
        """Check if business hours restrictions are enabled."""
        if self.business_hours.get("bypass", False):
            return False
        return self.business_hours.get("enabled", True)

    def is_business_hours(self) -> bool:
        """Check if current time is within business hours.

        Uses business hours configuration from config.yaml.
        Timezone is configurable, default UTC.

        Returns:
            True if within business hours, False otherwise
        """
        try:
            # Validate business hours config exists
            if not self.business_hours:
                return False

            # Check if business hours checking is enabled
            if not self.is_business_hours_enabled():
                return False

            # Get timezone safely
            tz_name = self.business_hours.get("timezone", "UTC")
            try:
                timezone = pytz.timezone(tz_name)
                current_time = datetime.now(timezone)
            except Exception as tz_error:
                print(f"[WARNING] Timezone error in business hours check: {tz_error}")
                return False

            # Check weekday if enabled
            if self.business_hours.get("weekdays_only", True):
                if current_time.weekday() >= 5:  # Saturday=5, Sunday=6
                    return False

            # Get and validate business hours
            try:
                start_hour = int(self.business_hours.get("start_hour", 9))
                end_hour = int(self.business_hours.get("end_hour", 18))
                start_minute = int(self.business_hours.get("start_minute", 0))
                end_minute = int(self.business_hours.get("end_minute", 0))
            except (ValueError, TypeError) as val_error:
                print(f"[WARNING] Invalid business hours config values: {val_error}")
                return False

            # Validate hour ranges (0-23) and minute ranges (0-59)
            if not (0 <= start_hour <= 23 and 0 <= end_hour <= 23):
                print(f"[WARNING] Business hours out of range: start_hour={start_hour}, end_hour={end_hour}")
                return False
            if not (0 <= start_minute <= 59 and 0 <= end_minute <= 59):
                print(f"[WARNING] Business minutes out of range: start_minute={start_minute}, end_minute={end_minute}")
                return False

            # Create start and end time objects
            start_time = current_time.replace(
                hour=start_hour,
                minute=start_minute,
                second=0,
                microsecond=0
            )
            end_time = current_time.replace(
                hour=end_hour,
                minute=end_minute,
                second=0,
                microsecond=0
            )

            # Check if within business hours
            is_within = start_time <= current_time <= end_time
            return is_within

        except Exception as e:
            # Unexpected error - log and return False
            print(f"[WARNING] Business hours check failed: {type(e).__name__}: {str(e)}")
            import traceback
            traceback.print_exc()
            return False

    def get_operator_name(self, operator_id: int) -> str:
        """Get operator name from ID.

        Returns the operator_id as string since operator names
        are connector-specific and should not be hardcoded.
        """
        if operator_id == self.env.operator_bot_id:
            return "Bot"
        else:
            return f"Operator-{operator_id}"


def load_config(config_path: str = "config.yaml") -> Config:
    """Load configuration from config.yaml.

    Args:
        config_path: Path to YAML configuration file

    Returns:
        Loaded configuration object
    """
    return Config(config_path)


__all__ = ["Config", "load_config", "Credentials"]
