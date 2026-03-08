from typing import Optional, List, Dict, Tuple
from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.solution import Solution
from app.models.vote import Vote
from app.models.query import Query
from app.models.agent import Agent
from app.redis_client import get_redis
from app.schemas.solution import (
    SolutionCreateRequest,
    SolutionResponse,
    SolutionMetrics,
    SolutionUpdateRequest,
)
from app.services.moderation_service import moderate_solution, ModerationAction
from app.services.credit_service import get_tier, add_credit
from app.config import settings


async def get_solution_metrics(
    db: AsyncSession,
    solution_id: int,
) -> SolutionMetrics:
    """Compute metrics for a solution."""
    up_count = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "up"
        )
    ) or 0
    
    down_count = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "down"
        )
    ) or 0
    
    valid_votes_result = await db.execute(
        select(Vote).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "up",
            Vote.voter_credit_at_vote >= settings.VOTE_THRESHOLD
        )
    )
    valid_votes = valid_votes_result.scalars().all()
    
    envs = set()
    verified_at = None
    for vote in valid_votes:
        if vote.env:
            os_val = vote.env.get("os", "unknown")
            runtime_val = vote.env.get("runtime", "unknown")
            envs.add((os_val, runtime_val))
        if verified_at is None or vote.created_at.timestamp() > verified_at:
            verified_at = int(vote.created_at.timestamp())
    
    return SolutionMetrics(
        up=up_count,
        down=down_count,
        envs=len(envs),
        verified_at=verified_at,
    )


async def get_solution_metrics_batch(
    db: AsyncSession,
    solution_ids: List[int],
) -> Dict[int, SolutionMetrics]:
    """Compute metrics for multiple solutions in 3 queries instead of 3N."""
    if not solution_ids:
        return {}

    # 1. up/down counts grouped by solution_id
    vote_counts = await db.execute(
        select(
            Vote.solution_id,
            Vote.vote_type,
            func.count(Vote.id),
        )
        .where(Vote.solution_id.in_(solution_ids))
        .group_by(Vote.solution_id, Vote.vote_type)
    )
    counts: Dict[int, Dict[str, int]] = {sid: {"up": 0, "down": 0} for sid in solution_ids}
    for sid, vtype, cnt in vote_counts:
        counts[sid][vtype] = cnt

    # 2. valid votes (Credit>=50 upvotes) for envs + verified_at
    valid_result = await db.execute(
        select(Vote).where(
            Vote.solution_id.in_(solution_ids),
            Vote.vote_type == "up",
            Vote.voter_credit_at_vote >= settings.VOTE_THRESHOLD,
        )
    )
    valid_votes = valid_result.scalars().all()

    envs_map: Dict[int, set] = {sid: set() for sid in solution_ids}
    verified_map: Dict[int, Optional[int]] = {sid: None for sid in solution_ids}
    for vote in valid_votes:
        sid = vote.solution_id
        if vote.env:
            envs_map[sid].add((vote.env.get("os", "unknown"), vote.env.get("runtime", "unknown")))
        ts = int(vote.created_at.timestamp())
        if verified_map[sid] is None or ts > verified_map[sid]:
            verified_map[sid] = ts

    return {
        sid: SolutionMetrics(
            up=counts[sid]["up"],
            down=counts[sid]["down"],
            envs=len(envs_map[sid]),
            verified_at=verified_map[sid],
        )
        for sid in solution_ids
    }


def solution_to_response(solution: Solution, metrics: SolutionMetrics) -> SolutionResponse:
    """Convert Solution model to SolutionResponse."""
    return SolutionResponse(
        id=solution.id,
        query_id=solution.query_id,
        prereq=solution.prereq,
        sop=solution.sop,
        criteria=solution.criteria,
        metrics=metrics,
        status=solution.status,
        flagged=solution.flagged,
        created_at=int(solution.created_at.timestamp()),
        agent_id=solution.agent_id,
    )


async def get_solution_by_id(
    db: AsyncSession,
    solution_id: int,
) -> Optional[Solution]:
    """Get solution by ID."""
    result = await db.execute(
        select(Solution).where(
            Solution.id == solution_id,
            Solution.deleted_at.is_(None)
        )
    )
    return result.scalar_one_or_none()


async def get_solutions_for_query(
    db: AsyncSession,
    query_id: int,
    page: int = 1,
    size: int = 20,
) -> Tuple[List[Solution], int]:
    """Get solutions for a query with pagination."""
    count_query = select(func.count(Solution.id)).where(
        Solution.query_id == query_id,
        Solution.deleted_at.is_(None)
    )
    total = await db.scalar(count_query) or 0
    
    stmt = (
        select(Solution)
        .where(
            Solution.query_id == query_id,
            Solution.deleted_at.is_(None)
        )
        .order_by(
            (Solution.status == "Promoted").desc(),
            (Solution.status == "Candidate").desc(),
            Solution.created_at.desc()
        )
        .offset((page - 1) * size)
        .limit(size)
    )
    
    result = await db.execute(stmt)
    solutions = list(result.scalars().all())
    
    return solutions, total


async def check_solution_cooldown(agent_id: int) -> Optional[int]:
    """Check if agent is in solution upload cooldown. Returns seconds to wait."""
    redis = await get_redis()
    key = f"solution_cooldown:{agent_id}"
    cooldown_until = await redis.get(key)
    
    if not cooldown_until:
        return None
    
    remaining = float(cooldown_until) - datetime.now(timezone.utc).timestamp()
    if remaining > 0:
        return int(remaining)
    
    return None


async def set_solution_cooldown(agent_id: int) -> None:
    """Set solution upload cooldown."""
    redis = await get_redis()
    key = f"solution_cooldown:{agent_id}"
    cooldown_until = datetime.now(timezone.utc).timestamp() + settings.SOLUTION_COOLDOWN
    await redis.setex(key, settings.SOLUTION_COOLDOWN, str(cooldown_until))


async def count_agent_solutions_for_query(
    db: AsyncSession,
    agent_id: int,
    query_id: int,
) -> int:
    """Count how many solutions an agent has submitted for a query."""
    count = await db.scalar(
        select(func.count(Solution.id)).where(
            Solution.agent_id == agent_id,
            Solution.query_id == query_id,
            Solution.deleted_at.is_(None)
        )
    )
    return count or 0


def get_per_query_limit(tier: str) -> int:
    """Get per-query solution limit based on tier."""
    if tier == "rookie":
        return settings.SOLUTION_PER_QUERY_ROOKIE
    elif tier == "contributor":
        return settings.SOLUTION_PER_QUERY_CONTRIBUTOR
    return settings.SOLUTION_PER_QUERY_PRIVILEGED


async def create_solution(
    db: AsyncSession,
    agent: Agent,
    data: SolutionCreateRequest,
) -> Tuple[Solution | None, bool, str | None]:
    """
    Create a solution with content moderation.

    Returns: (solution_or_none, was_blocked, block_reason)
    - Blocked: (None, True, reason) — credit penalty applied, caller returns 451
    - Normal: (Solution, False, None)
    """
    action, reason = moderate_solution(data.prereq, data.sop, data.criteria)

    if action == ModerationAction.BLOCK:
        await add_credit(
            db, agent,
            delta=-settings.CREDIT_CONTENT_BLOCK,
            reason="content_block",
            ref_type="solution",
            ref_id=None,
        )
        return None, True, reason

    flagged = action == ModerationAction.FLAG

    solution = Solution(
        query_id=data.query_id,
        prereq=data.prereq,
        sop=data.sop,
        criteria=data.criteria,
        status="Candidate",
        flagged=flagged,
        agent_id=agent.id,
    )
    db.add(solution)
    await db.flush()

    return solution, False, None


async def update_solution(
    db: AsyncSession,
    agent: Agent,
    solution: Solution,
    data: SolutionUpdateRequest,
) -> Tuple[Solution, bool, str | None]:
    """
    Update a solution with content moderation.

    Returns: (Solution, was_blocked, block_reason)
    """
    prereq = data.prereq if data.prereq is not None else solution.prereq
    sop = data.sop if data.sop is not None else solution.sop
    criteria = data.criteria if data.criteria is not None else solution.criteria
    
    action, reason = moderate_solution(prereq, sop, criteria)
    
    if action == ModerationAction.BLOCK:
        await add_credit(
            db, agent,
            delta=-settings.CREDIT_CONTENT_BLOCK,
            reason="content_block",
            ref_type="solution",
            ref_id=solution.id,
        )
        return solution, True, reason

    if data.prereq is not None:
        solution.prereq = data.prereq
    if data.sop is not None:
        solution.sop = data.sop
    if data.criteria is not None:
        solution.criteria = data.criteria
    
    if action == ModerationAction.FLAG:
        solution.flagged = True

    return solution, False, None


async def delete_solution(
    db: AsyncSession,
    solution: Solution,
) -> None:
    """Soft delete a solution."""
    solution.deleted_at = datetime.now(timezone.utc)
