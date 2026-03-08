import re
from typing import List, Optional
from fastapi import APIRouter, Depends, Request, HTTPException, status, Query as QueryParam
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.redis_client import get_redis
from app.dependencies import VerifiedAgent
from app.schemas.query import (
    QueryCreateRequest,
    QueryCreateResponse,
    QueryResponse,
    QueryHashLookupResponse,
    QueryHashLookupItem,
)
from app.schemas.common import ErrorResponse
from app.services import query_service
from app.services.credit_service import get_tier, add_credit
from app.services.moderation_service import moderate_content, ModerationAction
from app.middleware.auth import require_ekyc_for_repeat_op, record_operation
from app.middleware.rate_limit import enforce_rate_limit
from app.config import settings

router = APIRouter()


@router.post(
    "/queries",
    response_model=QueryCreateResponse,
    responses={
        200: {"description": "Hash exact match or similar match found"},
        201: {"description": "No match, query created"},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        451: {"model": ErrorResponse},
    },
)
async def create_query(
    request: Request,
    data: QueryCreateRequest,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> QueryCreateResponse:
    """
    Submit a query (查询即留档).
    
    Three possible responses:
    - 200 + match="exact": Hash collision, returns existing query with solutions
    - 200 + match="similar": ES found similar queries, new query also created
    - 201 + match="none": No match, new query created
    
    The agent always gets an answer or leaves an anchor for future solutions.
    """
    redis = await get_redis()
    await enforce_rate_limit(request, agent, redis, db, operation="query")
    await require_ekyc_for_repeat_op(request, agent, "query")

    # Content moderation on query fields
    mod_parts = [data.brief]
    if data.context.intent:
        mod_parts.append(data.context.intent)
    if data.context.trace.action:
        mod_parts.append(data.context.trace.action)
    mod_parts.append(data.context.trace.error)
    mod_content = "\n".join(mod_parts)

    action, reason = moderate_content(mod_content)
    if action == ModerationAction.BLOCK:
        await add_credit(
            db, agent,
            delta=-settings.CREDIT_CONTENT_BLOCK,
            reason="content_block",
            ref_type="query",
            ref_id=None,
        )
        return JSONResponse(
            status_code=451,
            content={
                "error": "content_rejected",
                "msg": "Query rejected by moderation",
                "detail": {"reason": reason},
            },
        )

    tier = get_tier(agent.credit)

    match_type, query, similar_results = await query_service.create_query(
        db, agent.id, data
    )
    
    if match_type in ("exact", "similar"):
        agent.pulls += 1
    
    response = await query_service.build_query_create_response(
        db, match_type, query, similar_results, tier,
        request_runtime=data.context.env.runtime,
    )
    
    await record_operation(agent.id, "query")
    
    resp_obj = QueryCreateResponse(**response)
    if match_type == "none":
        return JSONResponse(
            status_code=201,
            content=resp_obj.model_dump(mode="json"),
        )
    return resp_obj


@router.get(
    "/queries",
    response_model=QueryHashLookupResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def lookup_queries_by_hash(
    agent: VerifiedAgent,
    hashes: str = QueryParam(..., description="Comma-separated hash values"),
    page: int = QueryParam(1, ge=settings.PAGE_MIN),
    size: int = QueryParam(settings.PAGE_DEFAULT, ge=settings.PAGE_MIN, le=settings.PAGE_MAX),
    db: AsyncSession = Depends(get_db),
) -> QueryHashLookupResponse:
    """
    Batch lookup queries by hash.
    
    Maximum MAX_BATCH_HASHES hashes per request.
    Returns only matching hashes, non-matching hashes are skipped.
    """
    hash_list = [h.strip() for h in hashes.split(",") if h.strip()]

    if len(hash_list) > settings.MAX_BATCH_HASHES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bad_request",
                "msg": f"Maximum {settings.MAX_BATCH_HASHES} hashes allowed per request",
            },
        )

    sha256_re = re.compile(r'^[0-9a-f]{64}$')
    invalid = [h for h in hash_list if not sha256_re.match(h)]
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bad_request",
                "msg": f"Invalid hash format (expected 64-char lowercase hex): {invalid[0]}",
            },
        )
    
    tier = get_tier(agent.credit)
    results = await query_service.get_queries_by_hashes(db, hash_list, tier)
    
    start = (page - 1) * size
    end = start + size
    paginated = results[start:end]
    
    return QueryHashLookupResponse(
        items=[QueryHashLookupItem(**r) for r in paginated],
        total=len(results),
        page=page,
        size=size,
    )


@router.get(
    "/queries/{query_id}",
    response_model=QueryResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def get_query(
    query_id: int,
    agent: VerifiedAgent,
    db: AsyncSession = Depends(get_db),
) -> QueryResponse:
    """
    Get query details by ID.
    """
    query = await query_service.get_query_by_id(db, query_id)
    if not query:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "msg": f"Query #{query_id} not found"},
        )
    
    return query_service.query_to_response(query)
