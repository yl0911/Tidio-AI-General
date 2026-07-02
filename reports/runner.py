"""Daily report runner - orchestrates aggregation and MongoDB storage.

Called by the bot's midnight asyncio task and by standalone scripts.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from core.logging import log
from .aggregator import aggregate_for_date


def _yesterday_utc() -> str:
    """Return yesterday's date as YYYY-MM-DD in UTC."""
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    return yesterday.strftime("%Y-%m-%d")


async def generate_and_store(date_str: str | None = None) -> dict:
    """Aggregate daily data and upsert into dailyReports collection.

    Args:
        date_str: Date in YYYY-MM-DD format. Defaults to yesterday (UTC).

    Returns:
        The stored report document (without _id).
    """
    from ..core.db.connection import get_database

    target_date = date_str or _yesterday_utc()
    log.system("[DAILY REPORT]", f"Generating report for {target_date}...")

    report = aggregate_for_date(target_date)

    db = get_database()
    with db.get_session() as session:
        session.dailyReports.update_one(
            {"date": target_date},
            {"$set": report},
            upsert=True
        )

    log.success(
        "[DAILY REPORT] Stored",
        f"Date: {target_date} | "
        f"Captcha types: {len(report['captcha_counts'])} | "
        f"Tags: {len(report['tag_counts'])} | "
        f"Use cases: {len(report['use_case_counts'])} | "
        f"Visitors: {report['total_visitors_active']} | "
        f"Questions: {report['total_questions']}"
    )

    return report
