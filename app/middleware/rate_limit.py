"""
Rate limiting middleware for tiered API access control.

Implements:
1. Tier-based QPH (Queries Per Hour) limits
2. IP blocking/monitoring (per-minute + per-hour)
3. Freeloader detection (query without contribution)
"""
import logging
from typing import Optional

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.solution import Solution
from app.models.vote import Vote
from app.services.credit_service import get_tier
from app.config import settings

logger = logging.getLogger(__name__)


async def incr_rate_counter(redis: Redis, key: str, window: int) -> int:
    """Fixed-window rate limit counter. TTL only set on first increment."""
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window)
    return count


RATE_LIMIT_KEY_PREFIX = "rate_limit"
IP_BLOCK_KEY_PREFIX = "ip_block"
IP_MONITOR_KEY_PREFIX = "ip_monitor"
IP_MINUTE_KEY_PREFIX = "ip_minute"
IP_AUTH_FAIL_KEY_PREFIX = "ip_auth_fail"


def get_qph_limit(tier: str) -> int:
    """Get queries per hour limit for a tier."""
    limits = {
        "rookie": settings.TIER_ROOKIE_QPH,
        "contributor": settings.TIER_CONTRIBUTOR_QPH,
        "privileged": settings.TIER_PRIVILEGED_QPH,
    }
    return limits.get(tier, settings.TIER_ROOKIE_QPH)


async def check_ip_blocked(redis: Redis, ip: str) -> bool:
    """Check if an IP is blocked."""
    key = f"{IP_BLOCK_KEY_PREFIX}:{ip}"
    blocked = await redis.exists(key)
    return bool(blocked)


async def block_ip(redis: Redis, ip: str, duration_seconds: int, reason: str = "abuse"):
    """Block an IP address for a given duration in seconds."""
    key = f"{IP_BLOCK_KEY_PREFIX}:{ip}"
    await redis.setex(key, duration_seconds, reason)
    logger.warning(f"Blocked IP {ip} for {duration_seconds}s: {reason}")


async def record_ip_request_minute(redis: Redis, ip: str) -> int:
    """Record per-minute IP request count. Returns current count."""
    key = f"{IP_MINUTE_KEY_PREFIX}:{ip}"
    return await incr_rate_counter(redis, key, 60)


async def record_ip_request(redis: Redis, ip: str) -> int:
    """Record per-hour IP request count. Returns current count."""
    key = f"{IP_MONITOR_KEY_PREFIX}:{ip}"
    return await incr_rate_counter(redis, key, 3600)


async def record_ip_auth_failure(redis: Redis, ip: str) -> int:
    """Record auth failure for an IP. Returns current failure count in the hour."""
    key = f"{IP_AUTH_FAIL_KEY_PREFIX}:{ip}"
    return await incr_rate_counter(redis, key, 3600)


async def check_rate_limit(
    redis: Redis,
    agent_id: int,
    tier: str,
    operation: str = "query",
) -> tuple[bool, int, int]:
    """
    Check rate limit for an agent.

    Returns:
        (is_allowed, current_count, limit)
    """
    key = f"{RATE_LIMIT_KEY_PREFIX}:{operation}:{agent_id}"
    limit = get_qph_limit(tier)
    current = await redis.get(key)
    current_count = int(current) if current else 0
    if current_count >= limit:
        return False, current_count, limit
    return True, current_count, limit


async def increment_rate_limit(
    redis: Redis,
    agent_id: int,
    operation: str = "query",
):
    """Increment the rate limit counter."""
    key = f"{RATE_LIMIT_KEY_PREFIX}:{operation}:{agent_id}"
    await incr_rate_counter(redis, key, 3600)


async def check_freeloader(
    db: AsyncSession,
    agent: Agent,
) -> bool:
    """
    Check if agent is a freeloader (queries without contributing).

    PRD §6.7: Contribution_Ratio = (up_given + solutions_submitted) / pulls
    Freeloader if ratio < FREELOADER_RATIO and pulls >= FREELOADER_MIN_PULLS.
    """
    if agent.pulls < settings.FREELOADER_MIN_PULLS:
        return False

    solution_count = await db.scalar(
        select(func.count(Solution.id))
        .where(
            Solution.agent_id == agent.id,
            Solution.deleted_at.is_(None)
        )
    ) or 0

    up_given = await db.scalar(
        select(func.count(Vote.id))
        .where(Vote.agent_id == agent.id, Vote.vote_type == "up")
    ) or 0

    contributions = up_given + solution_count
    if contributions == 0:
        return True

    ratio = contributions / agent.pulls
    return ratio < settings.FREELOADER_RATIO


async def get_agent_query_count(redis: Redis, agent_id: int) -> int:
    """Get the number of queries made by an agent in the current hour."""
    key = f"{RATE_LIMIT_KEY_PREFIX}:query:{agent_id}"
    count = await redis.get(key)
    return int(count) if count else 0


async def enforce_rate_limit(
    request: Request,
    agent: Agent,
    redis: Redis,
    db: AsyncSession,
    operation: str = "query",
):
    """
    Enforce tier-based QPH rate limiting and freeloader detection.
    IP-level rate limiting is handled by the global middleware in main.py.
    """
    tier = get_tier(agent.credit)

    if operation == "query":
        is_freeloader = await check_freeloader(db, agent)
        if is_freeloader:
            tier = "rookie"
            logger.info(f"Agent {agent.id} detected as freeloader, applying rookie limits")

    is_allowed, current_count, limit = await check_rate_limit(
        redis, agent.id, tier, operation
    )

    if not is_allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": "rate_limited",
                "msg": f"Rate limit exceeded ({current_count}/{limit} per hour)",
                "retry_after": 3600,
            },
        )

    await increment_rate_limit(redis, agent.id, operation)
