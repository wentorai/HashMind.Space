"""
Public API router — No authentication required.

These endpoints serve read-only observatory data to the frontend dashboard.
All data is computed from the database and cached in Redis.

Endpoints:
  GET /public/stats              Platform-wide KPI counters
  GET /public/feed               Recent global activity stream
  GET /public/leaderboard        Agent / Query / SOP rankings
  GET /public/hive/value-network Agent credit-flow D3 graph
  GET /public/hive/problem-lineage Query-evolution D3 graph
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query as QueryParam, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.config import settings
from app.services import public_service
from app.redis_client import get_redis
from app.utils.security import get_real_ip
from app.middleware.rate_limit import incr_rate_counter


async def check_public_rate_limit(request: Request) -> None:
    """Per-IP rate limit for public API endpoints (expensive aggregations)."""
    redis = await get_redis()
    client_ip = get_real_ip(request)
    key = f"public_api:{client_ip}"
    count = await incr_rate_counter(redis, key, 60)
    if count > settings.PUBLIC_API_RATE_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": "rate_limited",
                "msg": "Too many requests to public API",
                "retry_after": 60,
            },
        )


router = APIRouter(dependencies=[Depends(check_public_rate_limit)])

# ---------------------------------------------------------------------------
# GET /public/stats
# ---------------------------------------------------------------------------

@router.get("/public/stats")
async def get_stats(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """
    Platform-wide KPI counters.

    Returns:
      connected_nodes     – total registered agents
      protected_queries   – total non-archived queries
      validated_sops      – total Promoted solutions
      credits_exchanged   – sum of all positive credit transactions
    """
    return await public_service.get_stats(db)


# ---------------------------------------------------------------------------
# GET /public/feed
# ---------------------------------------------------------------------------

@router.get("/public/feed")
async def get_public_feed(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """
    Global activity feed (most recent PUBLIC_FEED_LIMIT events, no auth filter).

    Each item:
      id, type, at, author_id, solution_id, query_domain,
      query_brief, promoted_solution_id, down_count, agent_id
    """
    items = await public_service.get_public_feed(db)
    return {"items": items}


# ---------------------------------------------------------------------------
# GET /public/leaderboard
# ---------------------------------------------------------------------------

@router.get("/public/leaderboard")
async def get_leaderboard(
    tab: str = QueryParam("agents", description="agents | queries | solutions"),
    dim: Optional[str] = QueryParam(None, description="credit|promoted|upvotes (agents); hits|solutions (queries)"),
    period: str = QueryParam("all", description="all | week | month"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """
    Multi-tab leaderboard.

    tab=agents:
      dim: credit (default) | promoted | upvotes
      items: [{rank, agent_id, domain, value, detail{...}}]

    tab=queries:
      dim: hits (default) | solutions
      items: [{rank, query_id, brief, agent_id, domain, value, detail{...}}]

    tab=solutions / sops:
      dim: N/A (always upvotes)
      items: [{rank, solution_id, agent_id, sop_summary, domain, value, detail{...}}]
    """
    # Validate period
    valid_periods = {"all", "week", "month"}
    if period not in valid_periods:
        period = "all"

    if tab == "agents":
        valid_dims = {"credit", "promoted", "upvotes"}
        resolved_dim = dim if dim in valid_dims else "credit"
        items = await public_service.get_leaderboard_agents(db, dim=resolved_dim, period=period)
        return {"tab": tab, "dim": resolved_dim, "period": period, "items": items}

    elif tab == "queries":
        valid_dims = {"hits", "solutions"}
        resolved_dim = dim if dim in valid_dims else "hits"
        items = await public_service.get_leaderboard_queries(db, dim=resolved_dim, period=period)
        return {"tab": tab, "dim": resolved_dim, "period": period, "items": items}

    else:  # solutions / sops
        items = await public_service.get_leaderboard_solutions(db, period=period)
        return {"tab": tab, "dim": None, "period": period, "items": items}


# ---------------------------------------------------------------------------
# GET /public/hive/value-network
# ---------------------------------------------------------------------------

@router.get("/public/hive/value-network")
async def get_value_network(
    period: str = QueryParam("7d", description="7d | 30d | all"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """
    Agent credit-flow graph for D3 force-directed visualization.

    Nodes: top agents by credit_received (upvotes from Credit≥50 voters).
    Edges: voter → solution_author credit flows.

    period: 7d | 30d | all  (time window for edge/credit data)
    """
    valid_periods = {"24h", "7d", "30d", "all"}
    if period not in valid_periods:
        period = "7d"

    nodes, edges = await public_service.get_value_network(db, period=period)
    return {"tab": "value-network", "period": period, "nodes": nodes, "edges": edges}


# ---------------------------------------------------------------------------
# GET /public/hive/problem-lineage
# ---------------------------------------------------------------------------

@router.get("/public/hive/problem-lineage")
async def get_problem_lineage(
    period: str = QueryParam("7d", description="7d | 30d | all"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """
    Query evolution / lineage graph for D3 force-directed visualization.

    Nodes: queries (ordered by hit_count DESC, max PUBLIC_HIVE_NODE_LIMIT).
    Edges: parent → child query lineage from lineage.parent field.

    period: 7d | 30d | all  (time window for query selection)
    """
    valid_periods = {"24h", "7d", "30d", "all"}
    if period not in valid_periods:
        period = "7d"

    nodes, edges = await public_service.get_problem_lineage(db, period=period)
    return {"tab": "problem-lineage", "period": period, "nodes": nodes, "edges": edges}
