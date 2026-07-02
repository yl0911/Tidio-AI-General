"""MongoDB aggregation pipelines for daily report data.

Each function queries a specific collection for a given UTC date range
and returns a dict of counts ready for the dailyReports document.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def _day_bounds(date_str: str) -> tuple[datetime, datetime]:
    """Return (start, end) UTC datetimes for a YYYY-MM-DD string."""
    year, month, day = map(int, date_str.split("-"))
    start = datetime(year, month, day, 0, 0, 0, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return start, end


def aggregate_captcha_counts(db_session: Any, date_str: str) -> dict[str, int]:
    """Count captcha type mentions from question_embeddings for the given day.

    Uses question_embeddings.captcha_mentioned[] + created_at.
    Each element in captcha_mentioned is counted as one mention.
    """
    start, end = _day_bounds(date_str)

    pipeline = [
        {"$match": {
            "created_at": {"$gte": start, "$lt": end},
            "captcha_mentioned": {"$exists": True, "$ne": []}
        }},
        {"$unwind": "$captcha_mentioned"},
        {"$group": {
            "_id": "$captcha_mentioned",
            "count": {"$sum": 1}
        }},
        {"$sort": {"count": -1}}
    ]

    results = list(db_session.question_embeddings.aggregate(pipeline))
    return {r["_id"]: r["count"] for r in results if r["_id"]}


def aggregate_tag_counts(db_session: Any, date_str: str) -> dict[str, int]:
    """Count business intelligence tag assignments from visitor_data for the given day.

    Uses visitor_data.profile.needs.tags[].tag_name + updated_at.
    A tag is counted once per visitor updated on that day.
    """
    start, end = _day_bounds(date_str)

    pipeline = [
        {"$match": {"updated_at": {"$gte": start, "$lt": end}}},
        {"$unwind": "$profile.needs.tags"},
        {"$group": {
            "_id": "$profile.needs.tags.tag_name",
            "count": {"$sum": 1}
        }},
        {"$sort": {"count": -1}}
    ]

    results = list(db_session.visitor_data.aggregate(pipeline))
    return {r["_id"]: r["count"] for r in results if r["_id"]}


def aggregate_use_case_counts(db_session: Any, date_str: str) -> dict[str, int]:
    """Count use case occurrences from visitor_data for the given day.

    Uses visitor_data.profile.needs.use_cases[] + updated_at.
    """
    start, end = _day_bounds(date_str)

    pipeline = [
        {"$match": {"updated_at": {"$gte": start, "$lt": end}}},
        {"$unwind": "$profile.needs.use_cases"},
        {"$group": {
            "_id": "$profile.needs.use_cases",
            "count": {"$sum": 1}
        }},
        {"$sort": {"count": -1}}
    ]

    results = list(db_session.visitor_data.aggregate(pipeline))
    return {r["_id"]: r["count"] for r in results if r["_id"]}


def aggregate_top_target_urls(db_session: Any, date_str: str, limit: int = 10) -> list[dict]:
    """Count target website domains from visitor_data for the given day.

    Returns top N domains as [{"domain": "ticketmaster.com", "count": 5}, ...].
    """
    start, end = _day_bounds(date_str)

    pipeline = [
        {"$match": {"updated_at": {"$gte": start, "$lt": end}}},
        {"$unwind": "$profile.needs.target_urls"},
        {"$group": {
            "_id": "$profile.needs.target_urls.domain",
            "count": {"$sum": 1}
        }},
        {"$sort": {"count": -1}},
        {"$limit": limit}
    ]

    results = list(db_session.visitor_data.aggregate(pipeline))
    return [{"domain": r["_id"], "count": r["count"]} for r in results if r["_id"]]


def aggregate_for_date(date_str: str) -> dict:
    """Run all aggregations for a given date and return a complete report dict.

    Args:
        date_str: Date in YYYY-MM-DD format (UTC).

    Returns:
        Dict ready to upsert into the dailyReports collection.
    """
    from ..core.db.connection import get_database

    db = get_database()
    start, end = _day_bounds(date_str)

    with db.get_session() as session:
        captcha_counts = aggregate_captcha_counts(session, date_str)
        tag_counts = aggregate_tag_counts(session, date_str)
        use_case_counts = aggregate_use_case_counts(session, date_str)
        top_target_urls = aggregate_top_target_urls(session, date_str)

        total_visitors_active = session.visitor_data.count_documents({
            "updated_at": {"$gte": start, "$lt": end}
        })
        total_questions = session.question_embeddings.count_documents({
            "created_at": {"$gte": start, "$lt": end}
        })

    return {
        "date": date_str,
        "generated_at": datetime.now(timezone.utc),
        "captcha_counts": captcha_counts,
        "tag_counts": tag_counts,
        "use_case_counts": use_case_counts,
        "top_target_urls": top_target_urls,
        "total_visitors_active": total_visitors_active,
        "total_questions": total_questions,
    }
