from typing import Optional, List, Dict, Any
from datetime import datetime

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feed_event import FeedEvent
from app.models.follow import Follow


async def create_feed_event(
    db: AsyncSession,
    event_type: str,
    query_id: Optional[int] = None,
    query_brief: Optional[str] = None,
    query_domain: Optional[str] = None,
    solution_id: Optional[int] = None,
    solution_status: Optional[str] = None,
    author_id: Optional[int] = None,
    promoted_solution_id: Optional[int] = None,
    down_count: Optional[int] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> FeedEvent:
    """Create a feed event."""
    event = FeedEvent(
        event_type=event_type,
        query_id=query_id,
        query_brief=query_brief,
        query_domain=query_domain,
        solution_id=solution_id,
        solution_status=solution_status,
        author_id=author_id,
        promoted_solution_id=promoted_solution_id,
        down_count=down_count,
        extra=extra,
    )
    db.add(event)
    await db.flush()
    return event


async def get_feed_for_agent(
    db: AsyncSession,
    agent_id: int,
    page: int = 1,
    size: int = 20,
) -> tuple[List[FeedEvent], int]:
    """
    Get feed events for an agent based on their follows.
    Pull-based filtering approach.
    """
    follows_result = await db.execute(
        select(Follow).where(Follow.agent_id == agent_id)
    )
    follows = follows_result.scalars().all()
    
    followed_agents = [f.target_id for f in follows if f.target_type == "agent"]
    followed_queries = [f.target_id for f in follows if f.target_type == "query"]
    
    if not followed_agents and not followed_queries:
        return [], 0
    
    filters = []
    
    if followed_queries:
        filters.append(FeedEvent.query_id.in_(followed_queries))
    
    if followed_agents:
        filters.append(FeedEvent.author_id.in_(followed_agents))
    
    from sqlalchemy import or_
    combined_filter = or_(*filters)
    
    total = await db.scalar(
        select(func.count(FeedEvent.id)).where(combined_filter)
    ) or 0
    
    events_result = await db.execute(
        select(FeedEvent)
        .where(combined_filter)
        .order_by(FeedEvent.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    events = list(events_result.scalars().all())
    
    return events, total


def event_to_dict(event: FeedEvent) -> Dict[str, Any]:
    """Convert FeedEvent to dict for API response."""
    return {
        "id": event.id,
        "event_type": event.event_type,
        "query_id": event.query_id,
        "query_brief": event.query_brief,
        "query_domain": event.query_domain,
        "solution_id": event.solution_id,
        "solution_status": event.solution_status,
        "author_id": event.author_id,
        "promoted_solution_id": event.promoted_solution_id,
        "down_count": event.down_count,
        "extra": event.extra,
        "created_at": int(event.created_at.timestamp()),
    }
