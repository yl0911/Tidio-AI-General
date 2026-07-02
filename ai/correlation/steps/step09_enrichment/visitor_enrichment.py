"""Visitor Enrichment Module - Generalized version.

Fetches visitor data using the platform connector instead of
hardcoded Tidio API calls. Works with any BaseConnector implementation.
"""

from typing import Optional, Dict
from core.logging import log


class VisitorEnrichment:
    """Manages visitor data fetching via platform connector.

    Generalized version that delegates to BaseConnector.fetch_visitor_info()
    instead of making direct Tidio API calls.
    """

    def __init__(self, config):
        """Initialize visitor enrichment.

        Args:
            config: Config object with visitor_enrichment section
        """
        self.config = config
        self.connector = None

    def set_connector(self, connector):
        """Set the platform connector for fetching visitor data.

        Args:
            connector: BaseConnector instance
        """
        self.connector = connector

    async def fetch_visitor_data(
        self,
        visitor_id: str,
        use_cache: bool = True
    ) -> Optional[Dict]:
        """Fetch visitor data using the platform connector.

        Uses connector.fetch_visitor_info() which returns a VisitorInfo object.
        Converts it to a dict format compatible with the enrichment pipeline.

        Args:
            visitor_id: Visitor ID
            use_cache: Whether to use response caching (default: True)

        Returns:
            Dict with visitor data or None if failed
        """
        if not visitor_id:
            return None

        if not self.connector:
            log.correlation(
                "[VISITOR ENRICHMENT] Skipped",
                "No connector configured; enrichment disabled",
                visitor_id=visitor_id
            )
            return None

        try:
            # Use connector's fetch_visitor_info method
            visitor_info = await self.connector.fetch_visitor_info(visitor_id)

            if visitor_info is None:
                log.correlation(
                    "[VISITOR ENRICHMENT] No visitor found",
                    "Using defaults (unknown/Anonymous)",
                    visitor_id=visitor_id
                )
                return None

            # Convert VisitorInfo to dict format expected by enrichment pipeline
            visitor_data = {
                "id": visitor_info.visitor_id,
                "email": visitor_info.email if visitor_info.email != "unknown" else None,
                "name": visitor_info.name if visitor_info.name != "Anonymous" else None,
                "firstName": visitor_info.name.split()[0] if visitor_info.name != "Anonymous" else None,
                "lastName": " ".join(visitor_info.name.split()[1:]) if visitor_info.name != "Anonymous" and len(visitor_info.name.split()) > 1 else None,
                "country": visitor_info.country if visitor_info.country != "unknown" else None,
                "city": visitor_info.city if visitor_info.city != "unknown" else None,
                "person_id": visitor_info.platform_data.get("person_id"),
                "tags": visitor_info.platform_data.get("tags", []),
                "properties": visitor_info.platform_data.get("properties", []),
                "browserLanguage": visitor_info.platform_data.get("browserLanguage"),
                "phone": visitor_info.platform_data.get("phone"),
            }

            log.correlation(
                "[VISITOR ENRICHMENT] Data fetched successfully",
                f"Email: {visitor_data.get('email', 'unknown')} | Name: {visitor_data.get('name', 'Anonymous')}",
                visitor_id=visitor_id
            )

            return visitor_data

        except Exception as e:
            log.error(
                "[ENRICHMENT] Exception",
                str(e)[:50],
                visitor_id=visitor_id
            )
            return None