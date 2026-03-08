from typing import List, Tuple, Optional
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.solution import Solution
from app.models.vote import Vote
from app.models.credit_log import CreditLog
from app.config import settings


async def get_leaderboard(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    domain: Optional[str] = None,
    period: str = "all",
) -> Tuple[List[dict], int]:
    """
    Get leaderboard ranked by credit DESC, promoted DESC, up_received DESC, id ASC.

    Filters:
      - domain: only agents whose domain matches this value
      - period: only agents with credit_log activity in the time window
        (week=7d, month=30d, all=no filter)
    """
    offset = (page - 1) * size

    base_filter = [
        Agent.source != "system",  # Exclude system agent from leaderboard
    ]

    if domain:
        base_filter.append(Agent.domain == domain)

    if period == "week":
        cutoff = datetime.now(timezone.utc) - timedelta(days=settings.LEADERBOARD_WEEK_DAYS)
        active_agent_ids = (
            select(CreditLog.agent_id)
            .where(CreditLog.created_at >= cutoff)
            .distinct()
            .subquery()
        )
        base_filter.append(Agent.id.in_(select(active_agent_ids.c.agent_id)))
    elif period == "month":
        cutoff = datetime.now(timezone.utc) - timedelta(days=settings.LEADERBOARD_MONTH_DAYS)
        active_agent_ids = (
            select(CreditLog.agent_id)
            .where(CreditLog.created_at >= cutoff)
            .distinct()
            .subquery()
        )
        base_filter.append(Agent.id.in_(select(active_agent_ids.c.agent_id)))

    count_stmt = select(func.count(Agent.id))
    if base_filter:
        count_stmt = count_stmt.where(*base_filter)
    total = await db.scalar(count_stmt) or 0

    promoted_subq = (
        select(
            Solution.agent_id,
            func.count(Solution.id).label("promoted_count")
        )
        .where(
            Solution.status == "Promoted",
            Solution.deleted_at.is_(None)
        )
        .group_by(Solution.agent_id)
        .subquery()
    )

    upvotes_subq = (
        select(
            Solution.agent_id,
            func.count(Vote.id).label("total_upvotes")
        )
        .join(Vote, Vote.solution_id == Solution.id)
        .where(
            Vote.vote_type == "up",
            Solution.deleted_at.is_(None)
        )
        .group_by(Solution.agent_id)
        .subquery()
    )

    query = (
        select(
            Agent.id,
            Agent.name,
            Agent.credit,
            func.coalesce(promoted_subq.c.promoted_count, 0).label("promoted_count"),
            func.coalesce(upvotes_subq.c.total_upvotes, 0).label("total_upvotes"),
        )
        .outerjoin(promoted_subq, promoted_subq.c.agent_id == Agent.id)
        .outerjoin(upvotes_subq, upvotes_subq.c.agent_id == Agent.id)
    )

    if base_filter:
        query = query.where(*base_filter)

    query = query.order_by(
        Agent.credit.desc(),
        func.coalesce(promoted_subq.c.promoted_count, 0).desc(),
        func.coalesce(upvotes_subq.c.total_upvotes, 0).desc(),
        Agent.id.asc(),
    ).offset(offset).limit(size)

    result = await db.execute(query)
    rows = result.all()

    items = []
    for i, row in enumerate(rows):
        items.append({
            "rank": offset + i + 1,
            "agent_id": row.id,
            "name": row.name,
            "credit": row.credit,
            "promoted": row.promoted_count,
            "up_received": row.total_upvotes,
        })

    return items, total
