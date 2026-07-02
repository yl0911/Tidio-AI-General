"""Correlation Queue - Background processing for visitor intelligence.

Processes correlation jobs one at a time with configurable delay,
ensuring correlation never blocks chat responses.

Key features:
- Single worker processes queue sequentially
- Configurable delay between items (default: 30s)
- Deduplication (visitor already in queue is skipped)
- Graceful shutdown with in-progress job completion
- Memory-bounded queue with LRU eviction
- MongoDB PERSISTENCE for restart-safe scheduling (survives bot restarts)
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, Callable, TYPE_CHECKING
from collections import OrderedDict

from core.logging import log

if TYPE_CHECKING:
    from .orchestrator import CorrelationOrchestrator, CorrelationContext
    from motor.motor_asyncio import AsyncIOMotorDatabase


@dataclass
class CorrelationJob:
    """A queued correlation job."""
    visitor_id: str
    visitor_email: Optional[str] = None
    correlation_type: str = "idle"  # "idle", "grace_expiry", "transfer", "workflow"
    queued_at: float = field(default_factory=time.time)
    context: Optional[Dict[str, Any]] = None  # Extra context (messages, etc.)

    @property
    def age_seconds(self) -> float:
        """How long this job has been in queue."""
        return time.time() - self.queued_at


class CorrelationQueue:
    """Background queue for correlation processing.

    Processes correlation jobs one at a time to ensure:
    1. Chat responses always have API slot priority
    2. Correlation doesn't flood the system
    3. Jobs are processed in order with delay between them

    Usage:
        queue = CorrelationQueue(
            orchestrator=correlation_orchestrator,
            delay_between_items=30,  # 30 seconds between jobs
            max_queue_size=100
        )
        await queue.start()

        # Enqueue jobs (from grace expiry, idle timeout, etc.)
        await queue.enqueue(visitor_id, correlation_type="grace_expiry")

        # Shutdown
        await queue.stop()
    """

    DEFAULT_DELAY = 30  # seconds between processing items
    DEFAULT_MAX_QUEUE = 100  # max items in queue
    MONGO_COLLECTION = "correlation_queue"  # MongoDB collection for persistence

    def __init__(
        self,
        orchestrator: 'CorrelationOrchestrator',
        delay_between_items: float = DEFAULT_DELAY,
        max_queue_size: int = DEFAULT_MAX_QUEUE,
        fetch_messages_func: Optional[Callable] = None,
        db: Optional['AsyncIOMotorDatabase'] = None,
    ):
        """Initialize correlation queue.

        Args:
            orchestrator: CorrelationOrchestrator instance to run jobs
            delay_between_items: Seconds to wait between processing jobs
            max_queue_size: Maximum jobs in queue before LRU eviction
            fetch_messages_func: Async function to fetch fresh messages for visitor
            db: MongoDB database for persistence (optional but recommended)
        """
        self.orchestrator = orchestrator
        self.delay_between_items = delay_between_items
        self.max_queue_size = max_queue_size
        self.fetch_messages_func = fetch_messages_func
        self.db = db

        # Queue storage (OrderedDict for FIFO + fast lookup)
        # Key: visitor_id, Value: CorrelationJob
        self._queue: OrderedDict[str, CorrelationJob] = OrderedDict()
        self._lock = asyncio.Lock()

        # Worker state
        self._worker_task: Optional[asyncio.Task] = None
        self._running = False
        self._current_job: Optional[CorrelationJob] = None

        # Shutdown handling
        self._shutdown_event = asyncio.Event()

        # Stats
        self._jobs_processed = 0
        self._jobs_failed = 0

    async def start(self) -> None:
        """Start the queue worker."""
        if self._running:
            log.warning("[CORRELATION-QUEUE] Already running")
            return

        # Load persisted jobs from MongoDB on startup (restart-safe)
        if self.db:
            await self._load_from_mongo()

        self._running = True
        self._shutdown_event.clear()
        self._worker_task = asyncio.create_task(self._worker_loop())
        self._worker_task.set_name("correlation_queue_worker")
        log.success(
            "[CORRELATION-QUEUE] Started",
            f"Delay: {self.delay_between_items}s | Max queue: {self.max_queue_size} | Persisted: {len(self._queue)} loaded"
        )

    # ============ MongoDB Persistence Methods ============

    async def _persist_to_mongo(self, job: CorrelationJob) -> bool:
        """Save a job to MongoDB for restart-safe persistence.

        Args:
            job: The correlation job to persist

        Returns:
            True if saved successfully
        """
        if not self.db:
            return False

        try:
            collection = self.db[self.MONGO_COLLECTION]
            await collection.update_one(
                {"visitor_id": job.visitor_id},
                {
                    "$set": {
                        "visitor_id": job.visitor_id,
                        "visitor_email": job.visitor_email,
                        "correlation_type": job.correlation_type,
                        "queued_at": job.queued_at,
                        "updated_at": datetime.utcnow()
                    },
                    "$setOnInsert": {
                        "created_at": datetime.utcnow()
                    }
                },
                upsert=True
            )
            return True
        except Exception as e:
            log.debug(f"[CORR-QUEUE] MongoDB persist failed: {str(e)[:50]}", visitor_id=job.visitor_id)
            return False

    async def _remove_from_mongo(self, visitor_id: str) -> bool:
        """Remove a completed job from MongoDB.

        Args:
            visitor_id: The visitor ID to remove

        Returns:
            True if removed successfully
        """
        if not self.db:
            return False

        try:
            collection = self.db[self.MONGO_COLLECTION]
            await collection.delete_one({"visitor_id": visitor_id})
            return True
        except Exception as e:
            log.debug(f"[CORR-QUEUE] MongoDB remove failed: {str(e)[:50]}", visitor_id=visitor_id)
            return False

    async def _load_from_mongo(self) -> int:
        """Load persisted jobs from MongoDB on startup.

        Jobs that were pending when the bot restarted will be restored
        and processed. This ensures correlation runs even after restarts.

        Returns:
            Number of jobs loaded
        """
        if not self.db:
            return 0

        try:
            collection = self.db[self.MONGO_COLLECTION]

            # Ensure TTL index for auto-cleanup of old entries (24 hours)
            try:
                await collection.create_index("visitor_id", unique=True)
                await collection.create_index("created_at", expireAfterSeconds=86400)
            except Exception:
                pass  # Index may already exist

            # Load all pending jobs
            cursor = collection.find({})
            docs = await cursor.to_list(length=self.max_queue_size)

            loaded = 0
            for doc in docs:
                visitor_id = doc.get("visitor_id")
                if not visitor_id or visitor_id in self._queue:
                    continue

                job = CorrelationJob(
                    visitor_id=visitor_id,
                    visitor_email=doc.get("visitor_email"),
                    correlation_type=doc.get("correlation_type", "restart_recovery"),
                    queued_at=doc.get("queued_at", time.time()),
                )
                self._queue[visitor_id] = job
                loaded += 1

                log.info(
                    "[CORR-QUEUE] Restored pending correlation",
                    f"Type: {job.correlation_type} | Age: {job.age_seconds:.0f}s",
                    visitor_id=visitor_id
                )

            if loaded > 0:
                log.success(
                    f"[CORR-QUEUE] Loaded {loaded} persisted jobs from MongoDB",
                    "Will process after restart"
                )

            return loaded

        except Exception as e:
            log.error(f"[CORR-QUEUE] Failed to load from MongoDB: {str(e)[:50]}")
            return 0

    async def stop(self, timeout: float = 60) -> None:
        """Stop the queue worker gracefully.

        Waits for current job to complete before stopping.

        Args:
            timeout: Max seconds to wait for current job
        """
        if not self._running:
            return

        log.info("[CORRELATION-QUEUE] Stopping...")
        self._running = False
        self._shutdown_event.set()

        if self._worker_task:
            try:
                await asyncio.wait_for(self._worker_task, timeout=timeout)
            except asyncio.TimeoutError:
                log.warning(
                    "[CORRELATION-QUEUE] Shutdown timeout",
                    f"Cancelling after {timeout}s"
                )
                self._worker_task.cancel()
                try:
                    await self._worker_task
                except asyncio.CancelledError:
                    pass

        log.success(
            "[CORRELATION-QUEUE] Stopped",
            f"Processed: {self._jobs_processed} | Failed: {self._jobs_failed}"
        )

    async def enqueue(
        self,
        visitor_id: str,
        visitor_email: Optional[str] = None,
        correlation_type: str = "idle",
        context: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Add a correlation job to the queue.

        If visitor already in queue, updates the job but keeps position.

        Args:
            visitor_id: Visitor ID to correlate
            visitor_email: Optional email for logging
            correlation_type: Type of trigger ("idle", "grace_expiry", "transfer", "workflow")
            context: Optional extra context (pre-fetched messages, etc.)

        Returns:
            True if enqueued (new or updated), False if rejected
        """
        async with self._lock:
            # Check if already in queue
            if visitor_id in self._queue:
                # Update context but keep position
                existing = self._queue[visitor_id]
                log.debug(
                    "[CORRELATION-QUEUE] Updated existing job",
                    f"Type: {existing.correlation_type} -> {correlation_type}",
                    visitor_id=visitor_id
                )
                existing.correlation_type = correlation_type
                if context:
                    existing.context = context
                return True

            # Check if at max capacity
            if len(self._queue) >= self.max_queue_size:
                # LRU eviction - remove oldest (first item)
                oldest_id, oldest_job = self._queue.popitem(last=False)
                log.warning(
                    "[CORRELATION-QUEUE] Queue full, evicting oldest",
                    f"Evicted: {oldest_id[:12]}... (age: {oldest_job.age_seconds:.0f}s)"
                )

            # Add new job
            job = CorrelationJob(
                visitor_id=visitor_id,
                visitor_email=visitor_email,
                correlation_type=correlation_type,
                context=context
            )
            self._queue[visitor_id] = job

            # Persist to MongoDB for restart-safety
            await self._persist_to_mongo(job)

            log.correlation(
                "[CORRELATION-QUEUE] Job enqueued",
                f"Type: {correlation_type} | Queue size: {len(self._queue)} | Persisted: MongoDB",
                visitor_id=visitor_id,
                email=visitor_email
            )

            return True

    async def remove(self, visitor_id: str) -> bool:
        """Remove a job from queue (if not already processing).

        Args:
            visitor_id: Visitor ID to remove

        Returns:
            True if removed, False if not found or already processing
        """
        async with self._lock:
            if visitor_id not in self._queue:
                return False

            # Don't remove if currently processing
            if self._current_job and self._current_job.visitor_id == visitor_id:
                log.debug(
                    "[CORRELATION-QUEUE] Cannot remove, currently processing",
                    visitor_id=visitor_id
                )
                return False

            del self._queue[visitor_id]
            log.debug("[CORRELATION-QUEUE] Job removed", visitor_id=visitor_id)
            return True

    async def _worker_loop(self) -> None:
        """Main worker loop - processes jobs one at a time."""
        while self._running:
            try:
                # Get next job
                job = await self._get_next_job()
                if not job:
                    # Queue empty - wait for shutdown or new items
                    try:
                        await asyncio.wait_for(
                            self._shutdown_event.wait(),
                            timeout=5.0  # Check every 5s for new items
                        )
                        # Shutdown signaled
                        break
                    except asyncio.TimeoutError:
                        continue

                # Process job
                await self._process_job(job)

                # Delay before next job (unless shutting down)
                if self._running and len(self._queue) > 0:
                    log.debug(
                        f"[CORRELATION-QUEUE] Waiting {self.delay_between_items}s before next job",
                        f"Queue size: {len(self._queue)}"
                    )
                    try:
                        await asyncio.wait_for(
                            self._shutdown_event.wait(),
                            timeout=self.delay_between_items
                        )
                        # Shutdown signaled during wait
                        break
                    except asyncio.TimeoutError:
                        pass  # Normal - continue to next job

            except asyncio.CancelledError:
                log.info("[CORRELATION-QUEUE] Worker cancelled")
                break
            except Exception as e:
                log.error(
                    "[CORRELATION-QUEUE] Worker error",
                    f"Error: {str(e)[:100]}"
                )
                await asyncio.sleep(5)  # Brief pause on error

    async def _get_next_job(self) -> Optional[CorrelationJob]:
        """Get next job from queue (FIFO)."""
        async with self._lock:
            if not self._queue:
                return None
            # Pop first item (oldest)
            visitor_id, job = self._queue.popitem(last=False)
            self._current_job = job
            return job

    async def _process_job(self, job: CorrelationJob) -> None:
        """Process a single correlation job."""
        start_time = time.time()

        log.correlation(
            "[CORRELATION-QUEUE] Processing job",
            f"Type: {job.correlation_type} | Age: {job.age_seconds:.0f}s | Queue: {len(self._queue)} remaining",
            visitor_id=job.visitor_id,
            email=job.visitor_email
        )

        try:
            # Fetch fresh messages if needed
            all_messages = []
            if job.context and 'messages' in job.context:
                all_messages = job.context['messages']
            elif self.fetch_messages_func:
                try:
                    all_messages = await self.fetch_messages_func(job.visitor_id)
                except Exception as e:
                    log.warning(
                        "[CORRELATION-QUEUE] Failed to fetch messages",
                        f"Error: {str(e)[:50]}",
                        visitor_id=job.visitor_id
                    )

            if not all_messages:
                log.warning(
                    "[CORRELATION-QUEUE] No messages to correlate",
                    "Skipping job",
                    visitor_id=job.visitor_id
                )
                self._current_job = None
                return

            # Build correlation context
            from .orchestrator import CorrelationContext

            context = CorrelationContext(
                visitor_id=job.visitor_id,
                correlation_type=job.correlation_type,
                all_messages=all_messages,
                unprocessed_messages=[],
                response_text_clean="",
                hash_value=f"queue_{job.visitor_id}_{int(time.time())}",
                visitor_email=job.visitor_email,
            )

            # Run correlation
            await self.orchestrator.run_correlation(context)

            duration = time.time() - start_time
            self._jobs_processed += 1

            log.success(
                "[CORRELATION-QUEUE] Job completed",
                f"Duration: {duration:.1f}s | Total processed: {self._jobs_processed}",
                visitor_id=job.visitor_id
            )

        except Exception as e:
            duration = time.time() - start_time
            self._jobs_failed += 1

            log.error(
                "[CORRELATION-QUEUE] Job failed",
                f"Error: {str(e)[:100]} | Duration: {duration:.1f}s",
                visitor_id=job.visitor_id
            )

        finally:
            self._current_job = None

    def get_stats(self) -> Dict[str, Any]:
        """Get queue statistics."""
        return {
            "queue_size": len(self._queue),
            "is_running": self._running,
            "current_job": self._current_job.visitor_id if self._current_job else None,
            "jobs_processed": self._jobs_processed,
            "jobs_failed": self._jobs_failed,
            "delay_between_items": self.delay_between_items,
        }

    def get_queued_visitors(self) -> list:
        """Get list of visitor IDs currently in queue."""
        return list(self._queue.keys())


__all__ = ["CorrelationQueue", "CorrelationJob"]
