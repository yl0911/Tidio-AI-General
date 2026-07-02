"""Correlation Prompt & Tag Manager with MongoDB hot-reload.

Manages all correlation prompts and tags with automatic 30s polling for updates.
Prompts stored in MongoDB 'sources' collection, tags in 'tags' collection.

Features:
- Loads all correlation prompts from MongoDB (with file fallback)
- Polls for updates every 30 seconds
- Updates in-memory cache when changes detected
- Tag reload mechanism with cache clearing
- Source cleanup for unused prompts
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Callable, Any
from hashlib import md5

from pymongo.database import Database

from core.logging import log


# ============================================================================
# PROMPT DEFINITIONS - Which prompts are used in correlation
# ============================================================================

# Prompts actively used in the system
# Filenames must match actual files in ai/correlation/steps/*/prompts/ or ai/bot/prompts/
USED_PROMPTS = {
    # Bot prompt (main)
    "bot_prompt": {
        "filename": "prompt.md",
        "step_folder": None,  # Special: lives in ai/bot/prompts/
        "description": "Main bot system prompt"
    },
    # Correlation prompts
    "correlation": {
        "filename": "extraction_prompt.md",
        "step_folder": "step02_extraction",
        "description": "Main Q&A extraction prompt"
    },
    "question_cleaning": {
        "filename": "question_cleaning_prompt.md",
        "step_folder": "step03_cleaning",
        "description": "Cleans and normalizes questions"
    },
    "question_cleaning_with_context": {
        "filename": "question_cleaning_with_context_prompt.md",
        "step_folder": "step03_cleaning",
        "description": "Cleans questions using answer context"
    },
    "metadata_extraction": {
        "filename": "metadata_extraction_prompt.md",
        "step_folder": "step05_metadata",
        "description": "Extracts topics and language"
    },
    "deduplication": {
        "filename": "deduplication_prompt.md",
        "step_folder": "step06_deduplication",
        "description": "Semantic duplicate detection"
    },
    "tag_classification": {
        "filename": "tag_classification_prompt.md",
        "step_folder": "step08_tagging",
        "description": "Classifies conversation tags for business intelligence"
    },
    "target_urls": {
        "filename": "target_urls_prompt.md",
        "step_folder": "step10_intelligence",
        "description": "Extracts target URLs from conversation"
    },
    "volume_extraction": {
        "filename": "volume_extraction_prompt.md",
        "step_folder": "step10_intelligence",
        "description": "Extracts captcha volume from conversation"
    },
    "company_research": {
        "filename": "company_research_prompt.md",
        "step_folder": "step10_intelligence",
        "description": "Researches company from email domain"
    }
}


class CorrelationPromptManager:
    """Manages correlation prompts with MongoDB hot-reload.

    Loads prompts from MongoDB 'sources' collection with file fallback.
    Polls for updates every 30 seconds and reloads on change.
    """

    _instance: Optional['CorrelationPromptManager'] = None
    _initialized: bool = False

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(
        self,
        db: Optional[Database] = None,
        poll_interval: int = 30,
        on_reload_callback: Optional[Callable[[str, str], Any]] = None
    ):
        """Initialize correlation prompt manager.

        Args:
            db: MongoDB database instance
            poll_interval: Seconds between update checks (default 30)
            on_reload_callback: Callback(prompt_key, new_content) on reload
        """
        if self._initialized:
            return

        self.db = db
        self.poll_interval = poll_interval
        self.on_reload_callback = on_reload_callback

        # Prompt cache: {key: {"content": str, "updated_at": str, "hash": str}}
        self._prompts: Dict[str, Dict[str, Any]] = {}

        # Polling state
        self._poll_task: Optional[asyncio.Task] = None
        self._running = False

        self._initialized = True

    async def initialize(self) -> None:
        """Load all prompts from MongoDB sources collection."""
        log.system("[PROMPTS] Initializing prompts from MongoDB...")

        # First, discover all prompts in MongoDB
        discovered_types = await self._discover_prompt_types()

        if discovered_types:
            log.system(f"[PROMPTS] Discovered {len(discovered_types)} prompts in MongoDB: {', '.join(discovered_types)}")

        # Load each discovered prompt
        for prompt_type in discovered_types:
            content, prompt_hash = await self._load_prompt_by_type(prompt_type)
            if content:
                self._prompts[prompt_type] = {
                    "content": content,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "hash": prompt_hash,
                    "source": "mongodb"
                }
                short_hash = prompt_hash[:8] if prompt_hash and len(prompt_hash) > 8 else prompt_hash
                log.system(
                    f"[PROMPTS] Loaded: {prompt_type}",
                    f"Query: type={prompt_type} | Size: {len(content)} chars | Hash: {short_hash}"
                )

        # Also load any USED_PROMPTS that weren't in MongoDB (file fallback)
        for key, prompt_def in USED_PROMPTS.items():
            if key not in self._prompts:
                content, prompt_hash = await self._load_prompt(key, prompt_def)
                if content:
                    self._prompts[key] = {
                        "content": content,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                        "hash": prompt_hash,
                        "source": "file"
                    }
                    short_hash = prompt_hash[:8] if prompt_hash and len(prompt_hash) > 8 else prompt_hash
                    log.system(
                        f"[PROMPTS] Loaded from file: {key}",
                        f"Size: {len(content)} chars | Hash: {short_hash}"
                    )

        loaded = len([p for p in self._prompts.values() if p.get("content")])
        log.success(
            "[PROMPTS] Prompts ready",
            f"Loaded {loaded} prompts ({len(discovered_types)} from MongoDB)"
        )

    async def _discover_prompt_types(self) -> List[str]:
        """Discover all prompt types in MongoDB sources collection."""
        if self.db is None:
            return []

        try:
            cursor = self.db.sources.find(
                {"type": {"$exists": True}, "content": {"$exists": True}},
                {"type": 1}
            )
            types = [doc["type"] for doc in cursor if doc.get("type")]
            return types
        except Exception as e:
            log.error(f"[PROMPTS] Failed to discover types: {str(e)[:50]}")
            return []

    async def _load_prompt_by_type(self, prompt_type: str) -> tuple[Optional[str], Optional[str]]:
        """Load a prompt from MongoDB by type."""
        if self.db is None:
            return None, None

        try:
            doc = self.db.sources.find_one({"type": prompt_type})
            if doc and doc.get("content"):
                return doc["content"], doc.get("hash")
        except Exception as e:
            log.warning(f"[PROMPTS] MongoDB load failed for {prompt_type}: {str(e)[:50]}")

        return None, None

    def _get_file_path(self, prompt_def: Dict) -> Path:
        """Get file path for a prompt definition.

        Paths are relative to the ai/ directory in the new project structure.
        """
        # Base directory: ai/ (2 levels up from ai/infrastructure/)
        ai_base = Path(__file__).parent.parent

        if prompt_def["step_folder"] is None:
            # Bot prompt lives in ai/bot/prompts/
            return ai_base / "bot" / "prompts" / prompt_def["filename"]
        else:
            # Correlation prompts live in step folders
            return ai_base / "correlation" / "steps" / prompt_def["step_folder"] / "prompts" / prompt_def["filename"]

    async def _load_prompt(self, key: str, prompt_def: Dict) -> tuple[Optional[str], Optional[str]]:
        """Load single prompt from MongoDB or file."""
        # Try MongoDB first
        if self.db is not None:
            try:
                doc = self.db.sources.find_one({"type": key})
                if doc and doc.get("content"):
                    return doc["content"], doc.get("hash")
            except Exception as e:
                log.warning(
                    f"[PROMPTS] MongoDB load failed for {key}",
                    f"Error: {str(e)[:50]}"
                )

        # Fallback to file (compute hash from content)
        try:
            file_path = self._get_file_path(prompt_def)

            if file_path.exists():
                content = file_path.read_text(encoding='utf-8')
                computed_hash = md5(content.encode()).hexdigest()[:8]
                return content, computed_hash
            else:
                log.warning(f"[PROMPTS] File not found: {file_path}")
        except Exception as e:
            log.warning(f"[PROMPTS] File load failed for {key}: {str(e)[:50]}")

        return None, None

    async def sync_to_files(self) -> Dict[str, bool]:
        """Sync prompts from MongoDB to local .md files."""
        if self.db is None:
            log.warning("[PROMPTS] No database, cannot sync to files")
            return {}

        log.system("[PROMPTS] Syncing MongoDB prompts to local files...")

        results: Dict[str, bool] = {}
        synced_count = 0
        skipped_count = 0

        for key, prompt_def in USED_PROMPTS.items():
            try:
                doc = self.db.sources.find_one({"type": key})

                if not doc or not doc.get("content"):
                    log.debug(f"[PROMPTS] No MongoDB content for: {key}")
                    skipped_count += 1
                    results[key] = False
                    continue

                content = doc["content"]
                file_path = self._get_file_path(prompt_def)

                file_path.parent.mkdir(parents=True, exist_ok=True)

                current_content = ""
                if file_path.exists():
                    current_content = file_path.read_text(encoding='utf-8')

                if current_content == content:
                    log.debug(f"[PROMPTS] Already synced: {key}")
                    results[key] = True
                    continue

                file_path.write_text(content, encoding='utf-8')

                content_hash = md5(content.encode()).hexdigest()[:8]
                log.success(
                    f"[PROMPTS] Synced: {key}",
                    f"File: {prompt_def['filename']} | Size: {len(content)} chars | Hash: {content_hash}"
                )

                synced_count += 1
                results[key] = True

            except Exception as e:
                log.error(f"[PROMPTS] Sync failed for {key}: {str(e)}")
                results[key] = False

        log.success(
            "[PROMPTS] File sync complete",
            f"Synced: {synced_count} | Skipped: {skipped_count} | Total: {len(USED_PROMPTS)}"
        )

        return results

    def get(self, key: str) -> str:
        """Get prompt by key."""
        prompt_data = self._prompts.get(key)
        return prompt_data["content"] if prompt_data else ""

    async def start_polling(self) -> None:
        """Start polling MongoDB for prompt updates."""
        if self._running:
            return

        if self.db is None:
            log.warning("[PROMPTS] No database, skipping polling")
            return

        self._running = True
        self._poll_task = asyncio.create_task(self._poll_loop())

        log.system(
            "[PROMPTS] Started MongoDB polling",
            f"Interval: {self.poll_interval}s | Prompts: {len(USED_PROMPTS)}"
        )

    async def stop_polling(self) -> None:
        """Stop polling for updates."""
        if not self._running:
            return

        self._running = False
        if self._poll_task:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass
            self._poll_task = None

        log.system("[PROMPTS] Stopped polling")

    async def _poll_loop(self) -> None:
        """Poll loop - checks all prompts for updates."""
        while self._running:
            try:
                await asyncio.sleep(self.poll_interval)
                await self._check_updates()
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error(f"[PROMPTS] Poll error: {str(e)[:50]}")

    async def _check_updates(self) -> None:
        """Check all prompts in MongoDB for updates."""
        if self.db is None:
            return

        updated_count = 0
        checked_count = 0

        try:
            cursor = self.db.sources.find(
                {"type": {"$exists": True}, "content": {"$exists": True}},
                {"type": 1, "content": 1, "hash": 1}
            )

            for doc in cursor:
                prompt_type = doc.get("type")
                if not prompt_type:
                    continue

                checked_count += 1

                new_content = doc["content"]
                new_hash = doc.get("hash", "")
                old_hash = self._prompts.get(prompt_type, {}).get("hash", "")

                if new_hash != old_hash:
                    updated_count += 1
                    self._prompts[prompt_type] = {
                        "content": new_content,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                        "hash": new_hash,
                        "source": "mongodb"
                    }

                    old_short = old_hash[:8] if old_hash and len(old_hash) > 8 else old_hash
                    new_short = new_hash[:8] if new_hash and len(new_hash) > 8 else new_hash
                    log.success(
                        f"[PROMPTS] Reloaded: {prompt_type}",
                        f"Hash: {old_short} -> {new_short} | Size: {len(new_content)} chars"
                    )

                    if self.on_reload_callback:
                        try:
                            if asyncio.iscoroutinefunction(self.on_reload_callback):
                                await self.on_reload_callback(prompt_type, new_content)
                            else:
                                self.on_reload_callback(prompt_type, new_content)
                        except Exception as e:
                            log.error(f"[PROMPTS] Callback error: {str(e)[:50]}")

        except Exception as e:
            log.error(f"[PROMPTS] Check updates failed: {str(e)[:50]}")

        if updated_count > 0:
            log.info(f"[Correlation Prompts] Checked MongoDB -> {updated_count} updated | {checked_count} checked")
        else:
            log.info(f"[Correlation Prompts] Checked MongoDB -> No changes | {checked_count} prompts checked")

    def get_stats(self) -> Dict[str, Any]:
        """Get prompt statistics."""
        return {
            "total_prompts": len(USED_PROMPTS),
            "loaded_prompts": len(self._prompts),
            "prompts": {
                key: {
                    "size": len(p.get("content", "")),
                    "hash": p.get("hash"),
                    "source": p.get("source"),
                    "updated_at": p.get("updated_at")
                }
                for key, p in self._prompts.items()
            }
        }


class TagManager:
    """Manages correlation tags with MongoDB hot-reload.

    Loads tags from MongoDB 'tags' collection.
    Polls for updates every 30 seconds and reloads on change.
    """

    _instance: Optional['TagManager'] = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(
        self,
        db: Optional[Database] = None,
        poll_interval: int = 30,
        on_reload_callback: Optional[Callable[[], Any]] = None
    ):
        """Initialize tag manager."""
        if hasattr(self, '_init_done') and self._init_done:
            return

        self.db = db
        self.poll_interval = poll_interval
        self.on_reload_callback = on_reload_callback

        self._tags: List[Dict] = []
        self._tags_hash: str = ""
        self._last_updated: Optional[str] = None
        self._match_cache: Dict[str, List[Dict]] = {}

        self._poll_task: Optional[asyncio.Task] = None
        self._running = False

        self._init_done = True

    async def initialize(self) -> bool:
        """Load tags from MongoDB."""
        if self.db is None:
            log.warning("[TAGS] No database, cannot load tags")
            return False

        return await self._load_tags()

    async def _load_tags(self) -> bool:
        """Load tags from MongoDB."""
        try:
            cursor = self.db.tags.find({})
            tags = list(cursor)

            if not tags:
                log.warning("[TAGS] No tags found in MongoDB")
                return False

            self._tags = []
            for tag in tags:
                self._tags.append({
                    "tag_id": tag.get("_id"),
                    "tag_name": tag.get("tag_name"),
                    "keywords": tag.get("keywords", []),
                    "category": tag.get("category"),
                    "priority": tag.get("priority", 1),
                    "section_mapping": tag.get("section_mapping"),
                    "description": tag.get("description"),
                    "subtopics": tag.get("subtopics", []),
                    "updated_at": tag.get("updated_at")
                })

            import json
            tags_json = json.dumps(
                sorted([t["tag_name"] for t in self._tags]),
                sort_keys=True
            )
            self._tags_hash = md5(tags_json.encode()).hexdigest()[:8]
            self._last_updated = datetime.now(timezone.utc).isoformat()

            self._match_cache.clear()

            log.success(
                "[TAGS] Loaded from MongoDB",
                f"Tags: {len(self._tags)} | Hash: {self._tags_hash}"
            )
            return True

        except Exception as e:
            log.error(f"[TAGS] Load failed: {str(e)[:50]}")
            return False

    async def reload_tags(self) -> bool:
        """Force reload tags from MongoDB."""
        old_hash = self._tags_hash
        success = await self._load_tags()

        if success and self._tags_hash != old_hash:
            log.success(
                "[TAGS] Reloaded with changes",
                f"Hash: {old_hash} -> {self._tags_hash}"
            )

            if self.on_reload_callback:
                try:
                    if asyncio.iscoroutinefunction(self.on_reload_callback):
                        await self.on_reload_callback()
                    else:
                        self.on_reload_callback()
                except Exception as e:
                    log.error(f"[TAGS] Callback error: {str(e)[:50]}")

        return success

    async def start_polling(self) -> None:
        """Start polling MongoDB for tag updates."""
        if self._running:
            return

        if self.db is None:
            log.warning("[TAGS] No database, skipping polling")
            return

        self._running = True
        self._poll_task = asyncio.create_task(self._poll_loop())

        log.system(
            "[TAGS] Started MongoDB polling",
            f"Interval: {self.poll_interval}s"
        )

    async def stop_polling(self) -> None:
        """Stop polling for updates."""
        if not self._running:
            return

        self._running = False
        if self._poll_task:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass
            self._poll_task = None

        log.system("[TAGS] Stopped polling")

    async def _poll_loop(self) -> None:
        """Poll loop - checks for tag updates."""
        while self._running:
            try:
                await asyncio.sleep(self.poll_interval)
                await self._check_updates()
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error(f"[TAGS] Poll error: {str(e)[:50]}")

    async def _check_updates(self) -> None:
        """Check for tag updates by comparing hash."""
        if self.db is None:
            return

        try:
            cursor = self.db.tags.find({}, {"tag_name": 1, "updated_at": 1})
            tags = list(cursor)

            import json
            tags_json = json.dumps(
                sorted([t.get("tag_name", "") for t in tags]),
                sort_keys=True
            )
            new_hash = md5(tags_json.encode()).hexdigest()[:8]

            if new_hash != self._tags_hash:
                log.info(
                    "[TAGS] Update detected",
                    f"Hash: {self._tags_hash} -> {new_hash}"
                )
                await self.reload_tags()

        except Exception as e:
            log.error(f"[TAGS] Check failed: {str(e)[:50]}")

    def clear_cache(self) -> None:
        """Clear tag matching cache."""
        self._match_cache.clear()
        log.system("[TAGS] Cache cleared")

    def get_stats(self) -> Dict[str, Any]:
        """Get tag statistics."""
        return {
            "total_tags": len(self._tags),
            "hash": self._tags_hash,
            "last_updated": self._last_updated,
            "cache_size": len(self._match_cache),
            "categories": list(set(t.get("category") for t in self._tags if t.get("category")))
        }


__all__ = [
    "CorrelationPromptManager",
    "TagManager",
    "USED_PROMPTS"
]