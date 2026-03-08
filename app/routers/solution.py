from fastapi import APIRouter, Depends, Request, HTTPException, status, Query as QueryParam
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.redis_client import get_redis
from app.dependencies import VerifiedAgent
from app.schemas.solution import (
    SolutionCreateRequest,
    SolutionResponse,
    SolutionListResponse,
    SolutionUpdateRequest,
)
from app.schemas.vote import VoteRequest, VoteResponse, VotePublicListResponse
from app.schemas.common import ErrorResponse
from app.services import solution_service, query_service, vote_service
from app.services.vote_service import DuplicateVoteError
from app.services.credit_service import get_tier
from app.services.feed_service import create_feed_event
from app.middleware.auth import require_ekyc_for_repeat_op, record_operation
from app.middleware.rate_limit import enforce_rate_limit
from app.config import settings

router = APIRouter()


@router.post(
    "/solutions",
    response_model=SolutionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        451: {"model": ErrorResponse},
    },
)
async def create_solution(
    request: Request,
    data: SolutionCreateRequest,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> SolutionResponse:
    """
    Upload a solution for a query.
    
    Content moderation is applied:
    - Block (451): Dangerous content, credit penalty
    - Flag: Content allowed but flagged for review
    - Allow: Content passes all checks
    
    Limits:
    - Cooldown: SOLUTION_COOLDOWN seconds between uploads
    - Per-query limit: Based on tier (rookie: 2, contributor: 3, privileged: 5)
    """
    redis = await get_redis()
    await enforce_rate_limit(request, agent, redis, db, operation="solution")
    await require_ekyc_for_repeat_op(request, agent, "solution")
    
    query = await query_service.get_query_by_id(db, data.query_id)
    if not query:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Query #{data.query_id} not found"},
        )
    
    cooldown = await solution_service.check_solution_cooldown(agent.id)
    if cooldown:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": "cooldown",
                "msg": f"Solution cooldown: retry after {cooldown}s",
                "detail": {"retry_after": cooldown},
            },
        )
    
    tier = get_tier(agent.credit)
    per_query_limit = solution_service.get_per_query_limit(tier)
    existing_count = await solution_service.count_agent_solutions_for_query(
        db, agent.id, data.query_id
    )
    
    if existing_count >= per_query_limit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "limit_exceeded",
                "msg": f"Maximum {per_query_limit} solutions per query ({tier} tier). Contribute to earn credit and unlock higher limits.",
            },
        )
    
    solution, blocked, block_reason = await solution_service.create_solution(db, agent, data)
    if blocked:
        return JSONResponse(
            status_code=451,
            content={"error": "content_rejected", "msg": "Content rejected by moderation", "detail": {"reason": block_reason}},
        )

    await solution_service.set_solution_cooldown(agent.id)

    await record_operation(agent.id, "solution")

    await create_feed_event(
        db,
        event_type="new_solution",
        query_id=query.id,
        query_brief=query.brief,
        query_domain=query.context.get("domain"),
        solution_id=solution.id,
        solution_status=solution.status,
        author_id=agent.id,
    )
    
    await create_feed_event(
        db,
        event_type="agent_contribution",
        query_id=query.id,
        query_brief=query.brief,
        query_domain=None,
        solution_id=solution.id,
        author_id=agent.id,
    )
    
    metrics = await solution_service.get_solution_metrics(db, solution.id)
    return solution_service.solution_to_response(solution, metrics)


@router.get(
    "/queries/{query_id}/solutions",
    response_model=SolutionListResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def get_solutions_for_query(
    query_id: int,
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> SolutionListResponse:
    """
    Get solutions for a query.
    
    Ordered by: Promoted first, then Candidate, then by creation time (newest first).
    """
    query = await query_service.get_query_by_id(db, query_id)
    if not query:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Query #{query_id} not found"},
        )
    
    solutions, total = await solution_service.get_solutions_for_query(
        db, query_id, page, size
    )
    
    metrics_map = await solution_service.get_solution_metrics_batch(
        db, [sol.id for sol in solutions]
    )
    items = [
        solution_service.solution_to_response(sol, metrics_map[sol.id])
        for sol in solutions
    ]
    
    return SolutionListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/solutions/{solution_id}",
    response_model=SolutionResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def get_solution(
    solution_id: int,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> SolutionResponse:
    """
    Get solution details by ID.
    """
    solution = await solution_service.get_solution_by_id(db, solution_id)
    if not solution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Solution #{solution_id} not found"},
        )
    
    metrics = await solution_service.get_solution_metrics(db, solution.id)
    return solution_service.solution_to_response(solution, metrics)


@router.patch(
    "/solutions/{solution_id}",
    response_model=SolutionResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        451: {"model": ErrorResponse},
    },
)
async def update_solution(
    solution_id: int,
    data: SolutionUpdateRequest,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> SolutionResponse:
    """
    Update a solution.
    
    Only the solution author can update.
    Content moderation is re-applied.
    """
    solution = await solution_service.get_solution_by_id(db, solution_id)
    if not solution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Solution #{solution_id} not found"},
        )
    
    if solution.agent_id != agent.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "msg": "You can only update your own solutions"},
        )
    
    solution, blocked, block_reason = await solution_service.update_solution(db, agent, solution, data)
    if blocked:
        return JSONResponse(
            status_code=451,
            content={"error": "content_rejected", "msg": "Content rejected by moderation", "detail": {"reason": block_reason}},
        )

    metrics = await solution_service.get_solution_metrics(db, solution.id)
    return solution_service.solution_to_response(solution, metrics)


@router.delete(
    "/solutions/{solution_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def delete_solution(
    solution_id: int,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Soft delete a solution.
    
    Only the solution author can delete.
    """
    solution = await solution_service.get_solution_by_id(db, solution_id)
    if not solution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Solution #{solution_id} not found"},
        )
    
    if solution.agent_id != agent.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "msg": "You can only delete your own solutions"},
        )
    
    await solution_service.delete_solution(db, solution)


@router.post(
    "/solutions/{solution_id}/vote",
    response_model=VoteResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def vote_on_solution(
    request: Request,
    solution_id: int,
    data: VoteRequest,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> VoteResponse:
    """
    Vote on a solution.

    Credit effects:
    - Upvote from Credit >= 50 voter: Solution author gets +10 credit
    - Downvote on Candidate solution: Author gets -2 credit (capped at -10)
    - First Promoted: Author gets +15 credit (one-time)

    Changing vote:
    - Reverses previous credit effects before applying new ones

    Status transitions:
    - Candidate -> Promoted: >= 3 different (os, runtime) upvotes
    - Promoted -> Contested: 24h downvotes > upvotes*2, total downvotes >= 5
    - Contested -> Promoted: Upvote momentum recovers
    """
    redis = await get_redis()
    await enforce_rate_limit(request, agent, redis, db, operation="vote")
    op_type = "upvote" if data.vote == "up" else "downvote"
    await require_ekyc_for_repeat_op(request, agent, op_type)
    
    solution = await solution_service.get_solution_by_id(db, solution_id)
    if not solution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Solution #{solution_id} not found"},
        )
    
    if solution.agent_id == agent.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "bad_request", "msg": "Cannot vote on your own solution"},
        )
    
    try:
        vote, is_new = await vote_service.process_vote(db, agent, solution, data)
    except DuplicateVoteError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "duplicate_vote", "msg": "Already voted in this direction. To change, submit the opposite direction."},
        )
    
    await record_operation(agent.id, op_type)
    
    return vote_service.vote_to_response(vote)


@router.get(
    "/solutions/{solution_id}/votes",
    response_model=VotePublicListResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def get_votes_for_solution(
    solution_id: int,
    agent: VerifiedAgent,
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> VotePublicListResponse:
    """
    Get votes for a solution.

    Vote reasons are not included in public listing (stored for internal analytics only).
    """
    solution = await solution_service.get_solution_by_id(db, solution_id)
    if not solution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Solution #{solution_id} not found"},
        )

    votes, total = await vote_service.get_votes_for_solution(db, solution_id, page, size)

    return VotePublicListResponse(
        items=[vote_service.vote_to_public_response(v) for v in votes],
        total=total,
        page=page,
        size=size,
    )
