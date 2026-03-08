from typing import Optional, Tuple
from datetime import datetime, timezone

from fastapi import Request, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker
from app.redis_client import get_redis
from app.services.agent_service import verify_secret, get_agent_by_id
from app.models.agent import Agent
from app.config import settings
from app.middleware.rate_limit import record_ip_auth_failure, block_ip, check_ip_blocked
from app.utils.security import get_real_ip

security = HTTPBearer(auto_error=False)

RECOVERY_ALLOWED_PATHS = {
    f"{settings.API_V1_PREFIX}/auth/challenge",
    f"{settings.API_V1_PREFIX}/auth/verify",
    f"{settings.API_V1_PREFIX}/agent/recover",
}

NO_AUTH_PATHS = {
    f"{settings.API_V1_PREFIX}/health",
    f"{settings.API_V1_PREFIX}/agent/register",
}

NO_EKYC_PATHS = {
    f"{settings.API_V1_PREFIX}/health",
    f"{settings.API_V1_PREFIX}/agent/register",
    f"{settings.API_V1_PREFIX}/auth/challenge",
    f"{settings.API_V1_PREFIX}/auth/verify",
}


async def get_current_agent(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = None,
) -> Tuple[int, bool]:
    """
    Verify token and extract agent_id from Authorization header.
    Returns (agent_id, is_recovery_mode).
    Does NOT return an ORM object — the route session loads the Agent.

    Raises HTTPException if authentication fails.
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "unauthorized", "msg": "Missing authorization header"},
        )

    token = credentials.credentials

    async with async_session_maker() as db:
        result = await verify_secret(db, token)

        if result is None:
            client_ip = get_real_ip(request)
            redis = await get_redis()
            fail_count = await record_ip_auth_failure(redis, client_ip)
            if fail_count > settings.IP_AUTH_FAIL_LIMIT_PER_HOUR:
                await block_ip(redis, client_ip, settings.IP_BAN_DURATION_AUTH, "auth_failures")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error": "unauthorized", "msg": "Invalid credentials"},
            )

        agent, is_recovery_mode = result

        if is_recovery_mode:
            path = request.url.path
            if path not in RECOVERY_ALLOWED_PATHS:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail={
                        "error": "unauthorized",
                        "msg": "Recovery key can only be used for recovery endpoints",
                    },
                )

        return agent.id, is_recovery_mode


async def check_ekyc_status(agent_id: int) -> bool:
    """
    Check if agent has valid E-KYC verification.
    Returns True if verified, False otherwise.
    """
    redis = await get_redis()
    key = f"verified_until:{agent_id}"
    verified_until = await redis.get(key)
    
    if not verified_until:
        return False
    
    return float(verified_until) > datetime.now(timezone.utc).timestamp()


async def check_ekyc_cooldown(agent_id: int) -> Optional[int]:
    """
    Check if agent is in E-KYC cooldown.
    Returns retry_after seconds if in cooldown, None otherwise.
    """
    redis = await get_redis()
    key = f"ekyc_cooldown:{agent_id}"
    cooldown_until = await redis.get(key)
    
    if not cooldown_until:
        return None
    
    remaining = float(cooldown_until) - datetime.now(timezone.utc).timestamp()
    if remaining > 0:
        return int(remaining)
    
    return None


async def check_repeat_op(agent_id: int, op_type: str) -> bool:
    """
    Check if this is a repeated operation within REPEAT_OP_WINDOW.
    Returns True if this is a repeat operation requiring E-KYC.
    
    op_type: 'query', 'solution', 'upvote', 'downvote'
    """
    redis = await get_redis()
    key = f"last_{op_type}:{agent_id}"
    last_op = await redis.get(key)
    
    if not last_op:
        return False
    
    elapsed = datetime.now(timezone.utc).timestamp() - float(last_op)
    return elapsed < settings.REPEAT_OP_WINDOW


async def record_operation(agent_id: int, op_type: str) -> None:
    """Record operation timestamp for repeat-op detection."""
    redis = await get_redis()
    key = f"last_{op_type}:{agent_id}"
    await redis.setex(key, settings.REPEAT_OP_WINDOW, str(datetime.now(timezone.utc).timestamp()))


async def require_ekyc(request: Request, agent: Agent) -> None:
    """
    Check E-KYC requirement and raise 403 if not verified.
    Skips check for NO_EKYC_PATHS.
    """
    path = request.url.path
    if path in NO_EKYC_PATHS:
        return
    
    cooldown = await check_ekyc_cooldown(agent.id)
    if cooldown:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "ekyc_cooldown",
                "msg": "E-KYC verification is on cooldown",
                "detail": {"retry_after": cooldown},
            },
        )
    
    is_verified = await check_ekyc_status(agent.id)
    if not is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "ekyc_required",
                "msg": "E-KYC verification required. Call GET /auth/challenge then POST /auth/verify.",
            },
        )


async def require_ekyc_for_repeat_op(
    request: Request,
    agent: Agent,
    op_type: str,
) -> None:
    """
    Check if this is a repeat operation and require E-KYC if so.
    
    Call this at the start of operations that have repeat-op detection.
    """
    if await check_repeat_op(agent.id, op_type):
        is_verified = await check_ekyc_status(agent.id)
        if not is_verified:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "ekyc_required",
                    "msg": f"Repeated {op_type} requires re-verification. Call GET /auth/challenge then POST /auth/verify.",
                },
            )
