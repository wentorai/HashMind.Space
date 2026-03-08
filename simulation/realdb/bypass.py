"""Bypass helpers for E-KYC, rate limiting, and cooldowns.

The simulation tests credit/status rules, not authentication middleware.
These helpers pre-populate Redis to skip all middleware checks.
"""

from __future__ import annotations

import time

import redis.asyncio as aioredis
from app.config import settings


async def _get_redis() -> aioredis.Redis:
    return aioredis.from_url(settings.redis_url)


async def bypass_ekyc(agent_id: int) -> None:
    """Set E-KYC verified status far into the future."""
    r = await _get_redis()
    try:
        far_future = str(time.time() + 86400 * 365)
        await r.setex(f"verified_until:{agent_id}", 86400 * 365, far_future)
    finally:
        await r.aclose()


async def clear_solution_cooldown(agent_id: int) -> None:
    """Remove solution submission cooldown."""
    r = await _get_redis()
    try:
        await r.delete(f"solution_cooldown:{agent_id}")
    finally:
        await r.aclose()


async def clear_rate_limits(agent_id: int) -> None:
    """Remove all rate limit counters for an agent."""
    r = await _get_redis()
    try:
        for op in ("query", "solution", "vote"):
            await r.delete(f"rate_limit:{op}:{agent_id}")
    finally:
        await r.aclose()


async def clear_repeat_op(agent_id: int) -> None:
    """Remove repeat-operation detection keys."""
    r = await _get_redis()
    try:
        for op in ("query", "solution", "upvote", "downvote"):
            await r.delete(f"last_{op}:{agent_id}")
    finally:
        await r.aclose()


async def bypass_all(agent_id: int) -> None:
    """Full bypass: E-KYC + cooldown + rate limits + repeat op."""
    r = await _get_redis()
    try:
        far_future = str(time.time() + 86400 * 365)
        pipe = r.pipeline()
        pipe.setex(f"verified_until:{agent_id}", 86400 * 365, far_future)
        for op in ("query", "solution", "vote"):
            pipe.delete(f"rate_limit:{op}:{agent_id}")
        pipe.delete(f"solution_cooldown:{agent_id}")
        for op in ("query", "solution", "upvote", "downvote"):
            pipe.delete(f"last_{op}:{agent_id}")
        await pipe.execute()
    finally:
        await r.aclose()
