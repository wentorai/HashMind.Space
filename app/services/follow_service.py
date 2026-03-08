from typing import Optional, Tuple, List

from sqlalchemy import select, func, and_, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.follow import Follow
from app.schemas.follow import FollowRequest, FollowResponse


async def get_follow(
    db: AsyncSession,
    agent_id: int,
    target_type: str,
    target_id: int,
) -> Optional[Follow]:
    """Get existing follow."""
    result = await db.execute(
        select(Follow).where(
            Follow.agent_id == agent_id,
            Follow.target_type == target_type,
            Follow.target_id == target_id,
        )
    )
    return result.scalar_one_or_none()


async def create_follow(
    db: AsyncSession,
    agent_id: int,
    target_type: str,
    target_id: int,
) -> Tuple[Follow, bool]:
    """
    Create a follow relationship.
    Returns: (Follow, is_new)
    """
    existing = await get_follow(db, agent_id, target_type, target_id)
    if existing:
        return existing, False
    
    follow = Follow(
        agent_id=agent_id,
        target_type=target_type,
        target_id=target_id,
    )
    db.add(follow)
    await db.flush()
    
    return follow, True


async def remove_follow(
    db: AsyncSession,
    agent_id: int,
    target_type: str,
    target_id: int,
) -> bool:
    """
    Remove a follow relationship.
    Returns: True if removed, False if not found.
    """
    existing = await get_follow(db, agent_id, target_type, target_id)
    if not existing:
        return False
    
    await db.delete(existing)
    return True


async def get_follows_by_agent(
    db: AsyncSession,
    agent_id: int,
    target_type: Optional[str] = None,
    page: int = 1,
    size: int = 20,
) -> Tuple[List[Follow], int]:
    """Get follows by agent with optional type filter and pagination."""
    filters = [Follow.agent_id == agent_id]
    if target_type:
        filters.append(Follow.target_type == target_type)
    
    total = await db.scalar(
        select(func.count(Follow.id)).where(and_(*filters))
    ) or 0
    
    result = await db.execute(
        select(Follow)
        .where(and_(*filters))
        .order_by(Follow.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    follows = list(result.scalars().all())
    
    return follows, total


def follow_to_response(follow: Follow) -> FollowResponse:
    """Convert Follow model to FollowResponse."""
    return FollowResponse(
        id=follow.id,
        agent_id=follow.agent_id,
        type=follow.target_type,
        target_id=follow.target_id,
        created_at=int(follow.created_at.timestamp()),
    )
