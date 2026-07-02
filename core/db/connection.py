"""MongoDB connection and lifecycle management.

Collections (7 total):
- conversations (full conversation history + raw API)
- visitor_data (visitor profiles + ALL enrichment incl. satisfaction, questions)
- tags (tag catalog/definitions - renamed from correlation_tags)
- sources (knowledge sources)
- question_embeddings (API-based embeddings with AI classification for dashboard analytics)
- error_logs (centralized error tracking for analytics, debugging, and monitoring)
- dailyReports (daily aggregated stats)
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Generator, Optional

from pymongo import MongoClient, ASCENDING, DESCENDING, TEXT
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError

from ..logging import log


class MongoDBConnection:
    """MongoDB database for training data with async support."""

    def __init__(
        self,
        connection_string: Optional[str] = None,
        database_name: str = "ai_bot"
    ):
        """Initialize MongoDB connection.

        Args:
            connection_string: MongoDB URI (from config.yaml)
            database_name: Database name (default: ai_bot)
        """
        self.connection_string = connection_string or "mongodb://localhost:27017"
        self.database_name = database_name
        self.client: Optional[MongoClient] = None
        self.db: Optional[Database] = None

        # Initialize connection and schema
        self._connect()
        self._init_schema()

        log.system("MongoDB initialized", f"Database: {self.database_name}")

    def _connect(self) -> None:
        """Establish MongoDB connection."""
        try:
            self.client = MongoClient(
                self.connection_string,
                serverSelectionTimeoutMS=5000,  # 5 second timeout
                connectTimeoutMS=5000,
                socketTimeoutMS=5000,
                maxPoolSize=20,   # Limit connection pool (default 100 wastes ~80 MB)
                minPoolSize=2,    # Keep 2 warm connections ready
            )

            # Test connection
            self.client.admin.command('ping')

            # Get database
            self.db = self.client[self.database_name]

            log.success("MongoDB connected", f"Server: {self.client.address}")

        except (ConnectionFailure, ServerSelectionTimeoutError) as e:
            log.error(f"Failed to connect to MongoDB: {str(e)}", "Check connection string")
            raise

    def _init_schema(self) -> None:
        """Create collections and indexes if they don't exist."""
        try:
            # Collection names (7 total)
            collections = [
                "conversations",
                "visitor_data",
                "tags",  # Renamed from correlation_tags
                "sources",
                "question_embeddings",  # API-based embeddings linked to visitor_id
                "error_logs",  # Centralized error tracking for analytics/debugging
                "dailyReports"  # Daily aggregated stats: captcha counts, tags, use cases
            ]

            # Create collections (MongoDB creates them automatically on first insert)
            for collection_name in collections:
                if collection_name not in self.db.list_collection_names():
                    self.db.create_collection(collection_name)

            # Helper function to create index safely
            def safe_create_index(collection, keys, **kwargs):
                try:
                    collection.create_index(keys, **kwargs)
                except Exception:
                    # Index already exists or conflicts - ignore
                    pass

            # Create indexes for visitor_data (using _id which is indexed by default)
            safe_create_index(self.db.visitor_data, [("email", ASCENDING)])
            safe_create_index(self.db.visitor_data, [("updated_at", DESCENDING)])

            # Create indexes for question_embeddings (API-based, linked to visitor_id)
            safe_create_index(self.db.question_embeddings, [("visitor_id", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("question_hash", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("created_at", DESCENDING)])

            # Dashboard analytics indexes for question_embeddings
            safe_create_index(self.db.question_embeddings, [("topic", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("intent", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("sentiment", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("responder", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("captcha_mentioned", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("language_code", ASCENDING)])
            # Compound indexes for common queries
            safe_create_index(self.db.question_embeddings, [("topic", ASCENDING), ("intent", ASCENDING)])
            safe_create_index(self.db.question_embeddings, [("visitor_id", ASCENDING), ("created_at", DESCENDING)])

            # Create indexes for tags (using _id as tag_id)
            safe_create_index(self.db.tags, [("tag_name", ASCENDING)])
            safe_create_index(self.db.tags, [("category", ASCENDING)])
            safe_create_index(self.db.tags, [("priority", DESCENDING)])
            safe_create_index(self.db.tags, [("updated_at", DESCENDING)])
            # Text index for searching keywords
            safe_create_index(self.db.tags, [("keywords", TEXT), ("tag_name", TEXT), ("description", TEXT)])

            # Create indexes for sources (prompt storage)
            safe_create_index(self.db.sources, [("type", ASCENDING)])
            safe_create_index(self.db.sources, [("updated_at", DESCENDING)])
            safe_create_index(self.db.sources, [("active", ASCENDING)])

            # Create indexes for conversations
            safe_create_index(self.db.conversations, [("visitor_id", ASCENDING)])
            safe_create_index(self.db.conversations, [("visitor_email", ASCENDING)])
            safe_create_index(self.db.conversations, [("last_message_timestamp", DESCENDING)])
            safe_create_index(self.db.conversations, [("first_message_timestamp", DESCENDING)])
            safe_create_index(self.db.conversations, [("message_counts.total", DESCENDING)])
            safe_create_index(self.db.conversations, [("message_counts.bot", DESCENDING)])
            safe_create_index(self.db.conversations, [("message_counts.support", DESCENDING)])
            safe_create_index(self.db.conversations, [("created_at", DESCENDING)])
            safe_create_index(self.db.conversations, [("updated_at", DESCENDING)])
            safe_create_index(self.db.conversations, [("visitor_id", ASCENDING), ("last_message_timestamp", DESCENDING)])

            # Create indexes for error_logs
            safe_create_index(self.db.error_logs, [("timestamp", DESCENDING)])
            safe_create_index(self.db.error_logs, [("error_type", ASCENDING)])
            safe_create_index(self.db.error_logs, [("error_code", ASCENDING)])
            safe_create_index(self.db.error_logs, [("visitor_id", ASCENDING)])
            safe_create_index(self.db.error_logs, [("severity", ASCENDING)])
            safe_create_index(self.db.error_logs, [("component", ASCENDING)])
            safe_create_index(self.db.error_logs, [("resolved", ASCENDING)])
            # Compound indexes for common queries
            safe_create_index(self.db.error_logs, [("timestamp", DESCENDING), ("error_type", ASCENDING)])
            safe_create_index(self.db.error_logs, [("timestamp", DESCENDING), ("severity", ASCENDING)])

            # Create indexes for dailyReports
            safe_create_index(self.db.dailyReports, [("date", ASCENDING)], unique=True)
            safe_create_index(self.db.dailyReports, [("generated_at", DESCENDING)])

            log.success(
                "MongoDB schema ready",
                f"7 collections initialized with indexes"
            )

        except Exception as e:
            log.error(f"Failed to initialize schema: {str(e)}", "Database may be corrupted")
            raise

    @contextmanager
    def get_session(self) -> Generator[Database, None, None]:
        """Context manager for database sessions.

        Provides same interface as SQLite version for compatibility.

        Usage:
            with db.get_session() as session:
                doc = session.visitor_data.find_one({"visitor_id": "123"})
        """
        try:
            yield self.db
        except Exception as e:
            log.error(f"MongoDB operation failed: {str(e)}", "Operation not completed")
            raise

    def get_collection(self, name: str) -> Collection:
        """Get a MongoDB collection by name."""
        return self.db[name]

    def get_stats(self) -> Dict[str, Any]:
        """Get database statistics for 7 collections."""
        try:
            stats = {
                "database_name": self.database_name,
                "server": str(self.client.address),
                # Core collections (7 total)
                "conversations": self.db.conversations.count_documents({}),
                "visitor_data": self.db.visitor_data.count_documents({}),
                "tags": self.db.tags.count_documents({}),
                "sources": self.db.sources.count_documents({}),
                "question_embeddings": self.db.question_embeddings.count_documents({}),
                "error_logs": self.db.error_logs.count_documents({}),
                "dailyReports": self.db.dailyReports.count_documents({})
            }
            return stats
        except Exception as e:
            log.error(f"Failed to get stats: {str(e)}")
            return {}

    def drop_all_collections(self) -> None:
        """WARNING: Drop all collections (for testing only)."""
        for collection_name in self.db.list_collection_names():
            self.db[collection_name].drop()
        log.warning("All collections dropped", f"Database: {self.database_name}")

    def disconnect(self) -> None:
        """Close MongoDB connection."""
        if self.client:
            self.client.close()
            log.system("MongoDB disconnected", "Connection closed")

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.disconnect()


# Global database instance
_mongodb_instance: Optional[MongoDBConnection] = None


def init_database(
    config=None,
    connection_string: Optional[str] = None,
    database_name: str = "ai_bot"
) -> MongoDBConnection:
    """Initialize global MongoDB instance.

    Args:
        config: Config object with database configuration (preferred method)
        connection_string: MongoDB URI (fallback if config not provided)
        database_name: Database name (default: ai_bot)
    """
    global _mongodb_instance
    if _mongodb_instance is None:
        # Get connection string from config.database if available
        if config and hasattr(config, 'database'):
            connection_string = config.database.get("uri", "mongodb://localhost:27017")
            database_name = config.database.get("database_name", "ai_bot")

        _mongodb_instance = MongoDBConnection(
            connection_string=connection_string,
            database_name=database_name
        )
    return _mongodb_instance


def get_database() -> MongoDBConnection:
    """Get global MongoDB instance (must call init_database first)."""
    global _mongodb_instance
    if _mongodb_instance is None:
        _mongodb_instance = MongoDBConnection()
    return _mongodb_instance
