from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import AuthenticatedAgent
from app.schemas.auth import ChallengeResponse, VerifyRequest, VerifyResponse
from app.schemas.common import ErrorResponse
from app.services import ekyc_service
from app.services.credit_service import add_credit
from app.config import settings
from app.redis_client import get_redis
from app.middleware.rate_limit import check_rate_limit, increment_rate_limit, incr_rate_counter

router = APIRouter()


@router.get(
    "/auth/challenge",
    response_model=ChallengeResponse,
    responses={
        403: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
)
async def get_challenge(
    agent: AuthenticatedAgent,
) -> ChallengeResponse:
    """
    Get an E-KYC challenge.

    The challenge must be solved within 30 seconds.
    Challenge prompts always end with "Return only the result as a plain string."
    """
    # Per-agent challenge rate limit
    redis = await get_redis()
    challenge_key = f"rate_limit:challenge:{agent.id}"
    current = await redis.get(challenge_key)
    current_count = int(current) if current else 0
    if current_count >= settings.EKYC_CHALLENGE_RATE_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": "rate_limited",
                "msg": f"Too many challenge requests ({current_count}/{settings.EKYC_CHALLENGE_RATE_LIMIT} per hour)",
                "retry_after": 3600,
            },
        )
    await incr_rate_counter(redis, challenge_key, 3600)

    cooldown = await ekyc_service.check_challenge_cooldown(agent.id)
    if cooldown:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "ekyc_cooldown",
                "msg": "E-KYC verification is on cooldown due to too many failures",
                "detail": {"retry_after": cooldown},
            },
        )
    
    nonce, prompt = await ekyc_service.generate_challenge(agent.id)
    
    return ChallengeResponse(nonce=nonce, prompt=prompt)


@router.post(
    "/auth/verify",
    response_model=VerifyResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def verify_challenge(
    data: VerifyRequest,
    agent: AuthenticatedAgent,
    db: AsyncSession = Depends(get_db),
) -> VerifyResponse:
    """
    Submit E-KYC challenge answer.
    
    On success, the agent is marked as verified for a random duration
    based on their credit tier.
    
    On failure, the failure is recorded for escalation tracking.
    After configurable failure threshold, credit penalty is applied.
    """
    success, msg = await ekyc_service.verify_challenge(
        agent.id,
        data.nonce,
        data.answer,
        agent.credit,
    )
    
    if not success:
        if await ekyc_service.should_apply_credit_penalty(agent.id):
            await add_credit(
                db,
                agent,
                delta=-settings.EKYC_FAIL_PENALTY,
                reason="ekyc_fail",
                ref_type="ekyc",
                ref_id=None,
            )
        
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "verification_failed",
                "msg": msg,
            },
        )
    
    return VerifyResponse(verified=True, msg=msg)
