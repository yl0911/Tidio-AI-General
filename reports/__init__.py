"""Daily report generation for AI Bot General.

Aggregates per-day statistics from MongoDB and stores them in the
dailyReports collection for PDF generation.
"""

from .runner import generate_and_store

__all__ = ["generate_and_store"]
