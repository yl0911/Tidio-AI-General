"""Centralized Schema Loading - All schemas loaded once at startup.

This module provides centralized schema loading for all AI structured outputs.
Schemas are loaded once when the module is first imported, then shared across
all threads/coroutines.

Usage:
    from tidio.ai.infrastructure.schemas import EXTRACTION_SCHEMA, BOT_RESPONSE_SCHEMA
    # or
    from ....infrastructure.schemas import EXTRACTION_SCHEMA  # from step files

Author: Tidio AI Bot Team
"""

import json
from pathlib import Path
from typing import Dict

class SchemaManager:
    """Manages loading and caching of JSON schemas for AI structured outputs."""

    _schemas: Dict[str, dict] = {}
    _initialized: bool = False

    @classmethod
    def initialize(cls) -> None:
        """Load all schemas once at startup.

        Called automatically on first schema access, but can be called
        explicitly during bot initialization for eager loading.
        """
        if cls._initialized:
            return

        base = Path(__file__).parent.parent  # tidio/ai/

        # Map of schema names to their file locations
        # JSON files stay in step folders, only loading is centralized
        schema_files = {
            # Bot response schema
            "bot_response": base / "bot" / "schemas" / "bot_response_json_schema.json",

            # Correlation step schemas
            "extraction": base / "correlation" / "steps" / "step02_extraction" / "schemas" / "extraction_json_schema.json",
            "question_cleaning": base / "correlation" / "steps" / "step03_cleaning" / "schemas" / "question_cleaning_json_schema.json",
            "metadata_extraction": base / "correlation" / "steps" / "step05_metadata" / "schemas" / "metadata_extraction_json_schema.json",
            "deduplication": base / "correlation" / "steps" / "step06_deduplication" / "schemas" / "deduplication_json_schema.json",
            "tag_classification": base / "correlation" / "steps" / "step08_tagging" / "schemas" / "tag_classification_json_schema.json",

            # Step 10 has multiple schemas
            "company_research": base / "correlation" / "steps" / "step10_intelligence" / "schemas" / "company_research_json_schema.json",
            "volume_extraction": base / "correlation" / "steps" / "step10_intelligence" / "schemas" / "volume_extraction_json_schema.json",
            "target_urls": base / "correlation" / "steps" / "step10_intelligence" / "schemas" / "target_urls_json_schema.json",
        }

        loaded_count = 0
        for name, path in schema_files.items():
            try:
                if path.exists():
                    with open(path, 'r', encoding='utf-8') as f:
                        cls._schemas[name] = json.load(f)
                    loaded_count += 1
                else:
                    print(f"[SCHEMA WARNING] Schema file not found: {path.name}")
            except Exception as e:
                print(f"[SCHEMA ERROR] Failed to load {name}: {str(e)[:50]}")

        cls._initialized = True

    @classmethod
    def get(cls, name: str) -> dict:
        """Get a schema by name.

        Args:
            name: Schema name (e.g., 'extraction', 'bot_response')

        Returns:
            Schema dict for OpenAI structured output

        Raises:
            KeyError: If schema name not found
        """
        if not cls._initialized:
            cls.initialize()

        if name not in cls._schemas:
            raise KeyError(f"Schema '{name}' not found. Available: {list(cls._schemas.keys())}")

        return cls._schemas[name]

    @classmethod
    def get_all_names(cls) -> list:
        """Get list of all available schema names."""
        if not cls._initialized:
            cls.initialize()
        return list(cls._schemas.keys())


# =============================================================================
# Module-level schema constants (loaded on first access via __getattr__)
# =============================================================================

class _LazySchemaLoader:
    """Lazy loader that initializes schemas on first attribute access."""

    def __getattr__(self, name: str) -> dict:
        schema_map = {
            "BOT_RESPONSE_SCHEMA": "bot_response",
            "EXTRACTION_SCHEMA": "extraction",
            "QUESTION_CLEANING_SCHEMA": "question_cleaning",
            "METADATA_EXTRACTION_SCHEMA": "metadata_extraction",
            "DEDUPLICATION_SCHEMA": "deduplication",
            "TAG_CLASSIFICATION_SCHEMA": "tag_classification",
            "COMPANY_RESEARCH_SCHEMA": "company_research",
            "VOLUME_EXTRACTION_SCHEMA": "volume_extraction",
            "TARGET_URLS_SCHEMA": "target_urls",
        }

        if name in schema_map:
            return SchemaManager.get(schema_map[name])

        raise AttributeError(f"Schema '{name}' not found")


# Create lazy loader instance
_loader = _LazySchemaLoader()

# Export schema constants that trigger lazy load on access
# This allows: from ...schemas import EXTRACTION_SCHEMA
def __getattr__(name: str) -> dict:
    """Module-level __getattr__ for lazy schema loading."""
    return getattr(_loader, name)


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    # Manager class
    "SchemaManager",

    # Schema constants (lazy loaded)
    "BOT_RESPONSE_SCHEMA",
    "EXTRACTION_SCHEMA",
    "QUESTION_CLEANING_SCHEMA",
    "METADATA_EXTRACTION_SCHEMA",
    "DEDUPLICATION_SCHEMA",
    "TAG_CLASSIFICATION_SCHEMA",
    "COMPANY_RESEARCH_SCHEMA",
    "VOLUME_EXTRACTION_SCHEMA",
    "TARGET_URLS_SCHEMA",
]
