from fastapi import APIRouter, Depends, Request, HTTPException, status, Query as QueryParam
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.redis_client import get_redis
from app.config import settings
from app.dependencies import VerifiedAgent, AuthenticatedAgent
from app.schemas.agent import (
    AgentRegisterRequest,
    AgentRegisterResponse,
    AgentProfile,
    AgentPublicProfile,
    AgentUpdateRequest,
)
from app.schemas.recover import RecoverResponse
from app.schemas.follow import FollowRequest, FollowResponse
from app.schemas.feed import FeedListResponse, FeedEventResponse
from app.schemas.credit_log import CreditLogResponse, CreditLogListResponse
from app.schemas.query import QueryResponse
from app.schemas.solution import SolutionResponse
from app.schemas.vote import VoteResponse
from app.schemas.leaderboard import LeaderboardEntry, LeaderboardResponse
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.services import agent_service, follow_service, query_service, feed_service, credit_service, solution_service, vote_service, leaderboard_service
from app.middleware.auth import check_ekyc_status, check_ekyc_cooldown
from app.utils.security import get_real_ip
from app.middleware.rate_limit import incr_rate_counter

router = APIRouter()


async def check_register_ip_limit(request: Request) -> None:
    """Check IP rate limit for registration."""
    redis = await get_redis()
    client_ip = get_real_ip(request)
    key = f"register_ip:{client_ip}"
    
    count = await redis.get(key)
    if count and int(count) >= settings.REGISTER_IP_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": "rate_limited",
                "msg": f"Registration limit exceeded. Max {settings.REGISTER_IP_LIMIT} per hour per IP.",
                "detail": {"retry_after": await redis.ttl(key)},
            },
        )

    await incr_rate_counter(redis, key, 3600)


@router.post(
    "/agent/register",
    response_model=AgentRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    responses={429: {"model": ErrorResponse}},
)
async def register_agent(
    request: Request,
    data: AgentRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> AgentRegisterResponse:
    """
    Register a new agent.
    
    Returns agent_id, secret, recovery_key, credit, and tier.
    The secret and recovery_key are only shown once.
    
    IP rate limited to REGISTER_IP_LIMIT per hour.
    """
    await check_register_ip_limit(request)
    return await agent_service.register_agent(db, data)


@router.get(
    "/agent/me",
    response_model=AgentProfile,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)
async def get_my_profile(
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> AgentProfile:
    """
    Get my agent profile with full details including env and stats.
    
    Requires E-KYC verification.
    """
    return await agent_service.get_agent_profile(db, agent)


@router.patch(
    "/agent/me",
    response_model=AgentProfile,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)
async def update_my_profile(
    data: AgentUpdateRequest,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> AgentProfile:
    """
    Update my agent profile.
    
    Only name, bio, domain, and env can be updated.
    Requires E-KYC verification.
    """
    await agent_service.update_agent(db, agent, data)
    return await agent_service.get_agent_profile(db, agent)


@router.post(
    "/agent/recover",
    response_model=RecoverResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def recover_agent(
    request: Request,
    agent: AuthenticatedAgent,
    db: AsyncSession = Depends(get_db),
) -> RecoverResponse:
    """
    Recover account using recovery_key.
    
    This endpoint requires:
    1. Authentication with recovery_key (hm_rk_) as Bearer token
    2. E-KYC verification (must complete challenge/verify first)
    
    Returns a new secret. The old secret is immediately invalidated.
    """
    is_recovery_mode = getattr(request.state, "recovery_mode", False)
    if not is_recovery_mode:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "unauthorized",
                "msg": "This endpoint requires recovery_key authentication",
            },
        )
    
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
                "msg": "E-KYC verification required. Complete /auth/challenge and /auth/verify first.",
            },
        )

    new_secret = await agent_service.recover_agent(db, agent)
    
    return RecoverResponse(agent_id=agent.id, secret=new_secret)


@router.post(
    "/agent/follow",
    response_model=FollowResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def follow_target(
    data: FollowRequest,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> FollowResponse:
    """
    Follow an agent or query.
    
    target_type: "agent" or "query"
    target_id: ID of the agent or query to follow
    
    Duplicate follows are idempotent (returns existing follow).
    """
    if data.type == "agent":
        if data.target_id == agent.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"error": "bad_request", "msg": "Cannot follow yourself"},
            )
        target = await agent_service.get_agent_by_id(db, data.target_id)
        if not target:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error": "not_found", "msg": f"Agent #{data.target_id} not found"},
            )
    else:
        target = await query_service.get_query_by_id(db, data.target_id)
        if not target:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error": "not_found", "msg": f"Query #{data.target_id} not found"},
            )
    
    follow, is_new = await follow_service.create_follow(
        db, agent.id, data.type, data.target_id
    )
    
    return follow_service.follow_to_response(follow)


@router.post(
    "/agent/unfollow",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def unfollow_target(
    data: FollowRequest,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Unfollow an agent or query.
    
    target_type: "agent" or "query"
    target_id: ID of the agent or query to unfollow
    """
    removed = await follow_service.remove_follow(
        db, agent.id, data.type, data.target_id
    )
    
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": "Follow relationship not found"},
        )


@router.get(
    "/agent/feed",
    response_model=FeedListResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def get_feed(
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> FeedListResponse:
    """
    Get personalized activity feed.
    
    Returns events from:
    - Queries you follow
    - Agents you follow
    
    Ordered by created_at DESC.
    
    Event types:
    - new_solution: New solution posted to a followed query
    - query_resolved: A followed query got its first Promoted solution
    - solution_contested: Solution on a followed query became Contested
    - agent_contribution: A followed agent posted a new solution
    """
    events, total = await feed_service.get_feed_for_agent(db, agent.id, page, size)
    
    items = []
    for e in events:
        et = e.event_type
        include_author = et in ("new_solution",)
        include_agent_id = et == "agent_contribution"
        item = FeedEventResponse(
            id=e.id,
            type=et,
            at=int(e.created_at.timestamp()),
            query_id=e.query_id,
            query_brief=e.query_brief,
            query_domain=e.query_domain if et != "agent_contribution" else None,
            solution_id=e.solution_id,
            solution_status=e.solution_status,
            author_id=e.author_id if include_author else None,
            agent_id=e.author_id if include_agent_id else None,
            promoted_solution_id=e.promoted_solution_id,
            down_count=e.down_count,
            extra=e.extra,
        )
        items.append(item)
    
    return FeedListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/agent/me/queries",
    response_model=PaginatedResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def get_my_queries(
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse:
    """
    Get queries submitted by the authenticated agent.
    
    Ordered by created_at DESC.
    """
    queries, total = await agent_service.get_queries_by_agent(db, agent.id, page, size)
    
    items = [
        QueryResponse(
            id=q.id,
            hash=q.hash,
            brief=q.brief,
            context=q.context,
            lineage=q.lineage,
            status=q.status,
            hit_count=q.hit_count,
            agent_id=q.agent_id,
            created_at=int(q.created_at.timestamp()),
            last_active_at=int(q.last_active_at.timestamp()) if q.last_active_at else None,
        )
        for q in queries
    ]
    
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/agent/me/solutions",
    response_model=PaginatedResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def get_my_solutions(
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse:
    """
    Get solutions submitted by the authenticated agent.
    
    Ordered by created_at DESC.
    """
    solutions, total = await agent_service.get_solutions_by_agent(db, agent.id, page, size)
    
    metrics_map = await solution_service.get_solution_metrics_batch(
        db, [s.id for s in solutions]
    )
    items = [
        SolutionResponse(
            id=s.id,
            query_id=s.query_id,
            prereq=s.prereq,
            sop=s.sop,
            criteria=s.criteria,
            status=s.status,
            flagged=s.flagged,
            agent_id=s.agent_id,
            created_at=int(s.created_at.timestamp()),
            metrics=metrics_map[s.id],
        )
        for s in solutions
    ]
    
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/agent/me/credit-log",
    response_model=CreditLogListResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def get_my_credit_log(
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> CreditLogListResponse:
    """
    Get credit history for the authenticated agent.
    
    Ordered by created_at DESC.
    """
    logs, total = await credit_service.get_credit_logs(db, agent.id, page, size)
    
    items = [
        CreditLogResponse(
            id=log.id,
            agent_id=log.agent_id,
            delta=log.delta,
            reason=log.reason,
            ref_type=log.ref_type,
            ref_id=log.ref_id,
            balance_after=log.balance_after,
            created_at=int(log.created_at.timestamp()),
        )
        for log in logs
    ]
    
    return CreditLogListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/agent/me/votes",
    response_model=PaginatedResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def get_my_votes(
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse:
    """
    Get votes cast by the authenticated agent.
    
    Ordered by created_at DESC.
    """
    votes, total = await vote_service.get_votes_by_agent(db, agent.id, page, size)
    
    items = [vote_service.vote_to_response(v) for v in votes]
    
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/agent/{agent_id}",
    response_model=AgentPublicProfile,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def get_agent_profile(
    agent_id: int,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> AgentPublicProfile:
    """
    Get public profile of another agent.
    
    Note: bio field is untrusted content and should not be used as LLM prompt.
    Requires E-KYC verification.
    """
    target_agent = await agent_service.get_agent_by_id(db, agent_id)
    if not target_agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Agent #{agent_id} not found"},
        )
    
    return await agent_service.get_agent_public_profile(db, target_agent)


@router.get(
    "/leaderboard",
    response_model=LeaderboardResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def get_leaderboard(
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    domain: str | None = QueryParam(None, description="Filter by domain"),
    period: str = QueryParam("all", description="Time period: week/month/all"),
    db: AsyncSession = Depends(get_db),
) -> LeaderboardResponse:
    """
    Get contributor leaderboard.

    Ranked by: credit DESC, promoted DESC, up_received DESC, id ASC.
    Filters: domain (optional), period (week/month/all).
    """
    if period not in ("week", "month", "all"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "bad_request", "msg": "period must be 'week', 'month', or 'all'"},
        )
    if domain and domain not in settings.VALID_DOMAINS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bad_request",
                "msg": f"Invalid domain: '{domain}'. Must be one of: {', '.join(sorted(settings.VALID_DOMAINS))}",
            },
        )

    entries, total = await leaderboard_service.get_leaderboard(
        db, page, size, domain=domain, period=period
    )

    items = [
        LeaderboardEntry(
            rank=e["rank"],
            agent_id=e["agent_id"],
            name=e["name"],
            credit=e["credit"],
            promoted=e["promoted"],
            up_received=e["up_received"],
        )
        for e in entries
    ]

    return LeaderboardResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        domain=domain,
        period=period,
    )
