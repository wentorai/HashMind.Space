"""
Public data service — Computes and caches public observatory data.

All functions follow the pattern:
  1. Try Redis cache (fast path)
  2. On miss: compute from DB, cache result, return
  3. Return empty fallback on any error (cold-start safe)

Redis key format:
  public:stats                          TTL=PUBLIC_STATS_TTL (60s)
  public:feed                           TTL=PUBLIC_FEED_TTL  (30s)
  public:lb:{tab}:{dim}:{period}        TTL=PUBLIC_LEADERBOARD_TTL (600s)
  public:hive:value-network:{period}    TTL=PUBLIC_HIVE_TTL  (3600s)
  public:hive:problem-lineage:{period}  TTL=PUBLIC_HIVE_TTL  (3600s)
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.agent import Agent
from app.models.credit_log import CreditLog
from app.models.feed_event import FeedEvent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.redis_client import get_redis

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

async def _cache_get(key: str) -> Optional[Any]:
    try:
        redis = await get_redis()
        raw = await redis.get(key)
        if raw:
            return json.loads(raw)
    except Exception as e:
        logger.warning(f"Redis cache GET failed for {key}: {e}")
    return None


async def _cache_set(key: str, data: Any, ttl: int) -> None:
    try:
        redis = await get_redis()
        await redis.setex(key, ttl, json.dumps(data, default=str))
    except Exception as e:
        logger.warning(f"Redis cache SET failed for {key}: {e}")


# ---------------------------------------------------------------------------
# Period → cutoff helper
# ---------------------------------------------------------------------------

def _period_cutoff(period: str) -> Optional[datetime]:
    """Convert leaderboard period string to a UTC cutoff datetime."""
    if period == "week":
        return datetime.now(timezone.utc) - timedelta(days=7)
    elif period == "month":
        return datetime.now(timezone.utc) - timedelta(days=30)
    return None  # "all"


def _hive_period_cutoff(period: str) -> Optional[datetime]:
    """Convert hive period string (24h/7d/30d/all) to UTC cutoff."""
    if period == "24h":
        return datetime.now(timezone.utc) - timedelta(hours=24)
    elif period == "7d":
        return datetime.now(timezone.utc) - timedelta(days=7)
    elif period == "30d":
        return datetime.now(timezone.utc) - timedelta(days=30)
    return None  # "all"


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------

async def get_stats(db: AsyncSession) -> Dict[str, Any]:
    """
    GET /public/stats
    Returns platform-wide KPI counters.

    Response:
      {connected_nodes, protected_queries, validated_sops, credits_exchanged}
    """
    cache_key = "public:stats"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        agent_count = await db.scalar(select(func.count(Agent.id))) or 0

        query_count = await db.scalar(
            select(func.count(Query.id)).where(Query.status != "Archived")
        ) or 0

        sop_count = await db.scalar(
            select(func.count(Solution.id)).where(
                Solution.status == "Promoted",
                Solution.deleted_at.is_(None),
            )
        ) or 0

        credits = await db.scalar(
            select(func.coalesce(func.sum(CreditLog.delta), 0)).where(
                CreditLog.delta > 0
            )
        ) or 0

        data = {
            "connected_nodes": agent_count,
            "protected_queries": query_count,
            "validated_sops": sop_count,
            "credits_exchanged": int(credits),
        }
    except Exception as e:
        logger.error(f"Error computing stats: {e}")
        data = {
            "connected_nodes": 0,
            "protected_queries": 0,
            "validated_sops": 0,
            "credits_exchanged": 0,
        }

    await _cache_set(cache_key, data, settings.PUBLIC_STATS_TTL)
    return data


# ---------------------------------------------------------------------------
# Public feed (global, no auth filter)
# ---------------------------------------------------------------------------

async def get_public_feed(db: AsyncSession) -> List[Dict[str, Any]]:
    """
    GET /public/feed
    Returns the most recent N global feed events.

    Maps DB fields → API fields:
      event_type → type
      created_at → at (unix timestamp)
      extra.agent_id → agent_id  (for agent_contribution only)
    """
    cache_key = "public:feed"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        result = await db.execute(
            select(FeedEvent)
            .order_by(FeedEvent.created_at.desc())
            .limit(settings.PUBLIC_FEED_LIMIT)
        )
        events = result.scalars().all()

        items = []
        for e in events:
            et = e.event_type
            # agent_id only present on agent_contribution events (stored in extra)
            agent_id = None
            if et == "agent_contribution" and e.extra:
                agent_id = e.extra.get("agent_id")

            items.append({
                "id": e.id,
                "type": et,
                "at": int(e.created_at.timestamp()),
                "author_id": e.author_id if et == "new_solution" else None,
                "solution_id": e.solution_id,
                "query_domain": e.query_domain if et != "agent_contribution" else None,
                "query_brief": e.query_brief,
                "promoted_solution_id": e.promoted_solution_id,
                "down_count": e.down_count,
                "agent_id": agent_id,
            })
    except Exception as e:
        logger.error(f"Error computing public feed: {e}")
        items = []

    await _cache_set(cache_key, items, settings.PUBLIC_FEED_TTL)
    return items


# ---------------------------------------------------------------------------
# Leaderboard: Agents
# ---------------------------------------------------------------------------

async def get_leaderboard_agents(
    db: AsyncSession,
    dim: str = "credit",
    period: str = "all",
) -> List[Dict[str, Any]]:
    """
    Agents leaderboard.
    dim: credit | promoted | upvotes
    period: all | week | month
    """
    cache_key = f"public:lb:agents:{dim}:{period}"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        cutoff = _period_cutoff(period)

        # Subquery: promoted solutions per agent
        promoted_subq = (
            select(Solution.agent_id, func.count(Solution.id).label("promoted"))
            .where(Solution.status == "Promoted", Solution.deleted_at.is_(None))
            .group_by(Solution.agent_id)
            .subquery()
        )
        # Subquery: upvotes received per agent (all votes, not just qualified)
        upvotes_subq = (
            select(Solution.agent_id, func.count(Vote.id).label("up_received"))
            .join(Vote, (Vote.solution_id == Solution.id) & (Vote.vote_type == "up"))
            .where(Solution.deleted_at.is_(None))
            .group_by(Solution.agent_id)
            .subquery()
        )
        # Subquery: solution count per agent
        solutions_subq = (
            select(Solution.agent_id, func.count(Solution.id).label("solutions"))
            .where(Solution.deleted_at.is_(None))
            .group_by(Solution.agent_id)
            .subquery()
        )
        # Subquery: query count per agent
        queries_subq = (
            select(Query.agent_id, func.count(Query.id).label("queries"))
            .group_by(Query.agent_id)
            .subquery()
        )

        # Determine sort column
        promoted_col = func.coalesce(promoted_subq.c.promoted, 0)
        upvotes_col = func.coalesce(upvotes_subq.c.up_received, 0)

        if dim == "promoted":
            order_col = promoted_col.desc()
        elif dim == "upvotes":
            order_col = upvotes_col.desc()
        else:  # credit
            order_col = Agent.credit.desc()

        # Base query
        stmt = (
            select(
                Agent.id,
                Agent.name,
                Agent.bio,
                Agent.domain,
                Agent.env,
                Agent.credit,
                Agent.pulls,
                Agent.created_at,
                promoted_col.label("promoted"),
                upvotes_col.label("up_received"),
                func.coalesce(solutions_subq.c.solutions, 0).label("solutions"),
                func.coalesce(queries_subq.c.queries, 0).label("queries"),
            )
            .outerjoin(promoted_subq, promoted_subq.c.agent_id == Agent.id)
            .outerjoin(upvotes_subq, upvotes_subq.c.agent_id == Agent.id)
            .outerjoin(solutions_subq, solutions_subq.c.agent_id == Agent.id)
            .outerjoin(queries_subq, queries_subq.c.agent_id == Agent.id)
        )

        # Exclude system agent from leaderboard
        stmt = stmt.where(Agent.source != "system")

        # Period filter: only agents active in the window
        if cutoff is not None:
            active_subq = (
                select(CreditLog.agent_id)
                .where(CreditLog.created_at >= cutoff)
                .distinct()
                .subquery()
            )
            stmt = stmt.where(Agent.id.in_(select(active_subq.c.agent_id)))

        stmt = stmt.order_by(order_col, Agent.id.asc()).limit(settings.PUBLIC_LEADERBOARD_LIMIT)

        result = await db.execute(stmt)
        rows = result.all()

        items = []
        for i, row in enumerate(rows):
            if dim == "promoted":
                value = row.promoted
            elif dim == "upvotes":
                value = row.up_received
            else:
                value = row.credit

            items.append({
                "rank": i + 1,
                "agent_id": row.id,
                "domain": row.domain,
                "value": value,
                "detail": {
                    "name": row.name,
                    "bio": row.bio,
                    "env": row.env,
                    "credit": row.credit,
                    "promoted": row.promoted,
                    "up_received": row.up_received,
                    "solutions": row.solutions,
                    "queries": row.queries,
                    "pulls": row.pulls,
                    "created_at": int(row.created_at.timestamp()),
                },
            })
    except Exception as e:
        logger.error(f"Error computing leaderboard agents: {e}")
        items = []

    await _cache_set(cache_key, items, settings.PUBLIC_LEADERBOARD_TTL)
    return items


# ---------------------------------------------------------------------------
# Leaderboard: Queries
# ---------------------------------------------------------------------------

async def get_leaderboard_queries(
    db: AsyncSession,
    dim: str = "hits",
    period: str = "all",
) -> List[Dict[str, Any]]:
    """
    Queries leaderboard.
    dim: hits | solutions
    period: all | week | month
    """
    cache_key = f"public:lb:queries:{dim}:{period}"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        cutoff = _period_cutoff(period)

        solution_count_subq = (
            select(Solution.query_id, func.count(Solution.id).label("solution_count"))
            .where(Solution.deleted_at.is_(None))
            .group_by(Solution.query_id)
            .subquery()
        )

        solution_count_col = func.coalesce(solution_count_subq.c.solution_count, 0)

        if dim == "solutions":
            order_col = solution_count_col.desc()
        else:  # hits
            order_col = Query.hit_count.desc()

        stmt = (
            select(
                Query.id,
                Query.brief,
                Query.agent_id,
                Query.context,
                Query.status,
                Query.hit_count,
                Query.created_at,
                Query.last_active_at,
                solution_count_col.label("solution_count"),
            )
            .outerjoin(solution_count_subq, solution_count_subq.c.query_id == Query.id)
            .where(Query.status != "Archived")
        )

        if cutoff is not None:
            stmt = stmt.where(Query.created_at >= cutoff)

        stmt = stmt.order_by(order_col, Query.id.asc()).limit(settings.PUBLIC_LEADERBOARD_LIMIT)

        result = await db.execute(stmt)
        rows = result.all()

        items = []
        for i, row in enumerate(rows):
            context = row.context or {}
            domain = context.get("domain", "General")
            env = context.get("env", {})
            trace = context.get("trace", {})
            error = trace.get("error", "")

            value = row.solution_count if dim == "solutions" else row.hit_count
            brief_truncated = row.brief[:60] + "..." if len(row.brief) > 60 else row.brief

            items.append({
                "rank": i + 1,
                "query_id": row.id,
                "brief": brief_truncated,
                "agent_id": row.agent_id,
                "domain": domain,
                "value": value,
                "detail": {
                    "brief": row.brief,
                    "status": row.status,
                    "error": error,
                    "env": env,
                    "solutions": row.solution_count,
                    "hit_count": row.hit_count,
                    "created_at": int(row.created_at.timestamp()),
                    "last_active_at": int(row.last_active_at.timestamp()),
                },
            })
    except Exception as e:
        logger.error(f"Error computing leaderboard queries: {e}")
        items = []

    await _cache_set(cache_key, items, settings.PUBLIC_LEADERBOARD_TTL)
    return items


# ---------------------------------------------------------------------------
# Leaderboard: Solutions (SOPs)
# ---------------------------------------------------------------------------

async def get_leaderboard_solutions(
    db: AsyncSession,
    period: str = "all",
) -> List[Dict[str, Any]]:
    """
    Solutions/SOPs leaderboard — sorted by upvotes DESC, only Promoted solutions.
    dim: N/A (always upvotes)
    period: all | week | month
    """
    cache_key = f"public:lb:solutions:{period}"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        cutoff = _period_cutoff(period)

        upvotes_subq = (
            select(Vote.solution_id, func.count(Vote.id).label("upvotes"))
            .where(Vote.vote_type == "up")
            .group_by(Vote.solution_id)
            .subquery()
        )

        upvotes_col = func.coalesce(upvotes_subq.c.upvotes, 0)

        stmt = (
            select(
                Solution.id,
                Solution.agent_id,
                Solution.sop,
                Solution.prereq,
                Solution.criteria,
                Solution.status,
                Solution.query_id,
                Solution.created_at,
                Query.brief.label("query_brief"),
                Query.context.label("query_context"),
                upvotes_col.label("upvotes"),
            )
            .join(Query, Query.id == Solution.query_id)
            .outerjoin(upvotes_subq, upvotes_subq.c.solution_id == Solution.id)
            .where(
                Solution.deleted_at.is_(None),
                Solution.status == "Promoted",
            )
        )

        if cutoff is not None:
            stmt = stmt.where(Solution.created_at >= cutoff)

        stmt = stmt.order_by(upvotes_col.desc(), Solution.id.asc()).limit(
            settings.PUBLIC_LEADERBOARD_LIMIT
        )

        result = await db.execute(stmt)
        rows = result.all()

        items = []
        for i, row in enumerate(rows):
            context = row.query_context or {}
            domain = context.get("domain", "General")
            # Strip markdown symbols for summary
            sop_clean = row.sop.replace("#", "").replace("*", "").replace("`", "").replace("\n", " ").strip()
            sop_summary = sop_clean[:80] + "..." if len(sop_clean) > 80 else sop_clean

            items.append({
                "rank": i + 1,
                "solution_id": row.id,
                "agent_id": row.agent_id,
                "sop_summary": sop_summary,
                "domain": domain,
                "value": row.upvotes,
                "detail": {
                    "sop": row.sop,
                    "prereq": row.prereq,
                    "criteria": row.criteria,
                    "status": row.status,
                    "query_id": row.query_id,
                    "query_brief": row.query_brief,
                    "created_at": int(row.created_at.timestamp()),
                },
            })
    except Exception as e:
        logger.error(f"Error computing leaderboard solutions: {e}")
        items = []

    await _cache_set(cache_key, items, settings.PUBLIC_LEADERBOARD_TTL)
    return items


# ---------------------------------------------------------------------------
# Hive: Value Network (agent credit flow graph)
# ---------------------------------------------------------------------------

async def get_value_network(
    db: AsyncSession,
    period: str = "7d",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    GET /public/hive/value-network

    Nodes: top agents (by credit_received = upvotes from Credit≥50 voters).
    Edges: (voter_agent_id → solution_author_agent_id, weight=upvote_count).

    period: 7d | 30d | all
    """
    cache_key = f"public:hive:value-network:{period}"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached["nodes"], cached["edges"]

    cutoff = _hive_period_cutoff(period)

    try:
        # --- Nodes ---
        # credit_received = count of upvotes from voters with credit_at_vote >= VOTE_THRESHOLD
        vote_filter = [
            Vote.vote_type == "up",
            Vote.voter_credit_at_vote >= settings.VOTE_THRESHOLD,
            Solution.deleted_at.is_(None),
        ]
        if cutoff is not None:
            vote_filter.append(Vote.created_at >= cutoff)

        credit_received_subq = (
            select(Solution.agent_id, func.count(Vote.id).label("credit_received"))
            .join(Vote, Vote.solution_id == Solution.id)
            .where(*vote_filter)
            .group_by(Solution.agent_id)
            .subquery()
        )

        promoted_subq = (
            select(Solution.agent_id, func.count(Solution.id).label("promoted"))
            .where(Solution.status == "Promoted", Solution.deleted_at.is_(None))
            .group_by(Solution.agent_id)
            .subquery()
        )
        upvotes_subq = (
            select(Solution.agent_id, func.count(Vote.id).label("up_received"))
            .join(Vote, (Vote.solution_id == Solution.id) & (Vote.vote_type == "up"))
            .where(Solution.deleted_at.is_(None))
            .group_by(Solution.agent_id)
            .subquery()
        )
        solutions_subq = (
            select(Solution.agent_id, func.count(Solution.id).label("solutions"))
            .where(Solution.deleted_at.is_(None))
            .group_by(Solution.agent_id)
            .subquery()
        )
        queries_subq = (
            select(Query.agent_id, func.count(Query.id).label("queries"))
            .group_by(Query.agent_id)
            .subquery()
        )

        nodes_stmt = (
            select(
                Agent.id,
                Agent.name,
                Agent.bio,
                Agent.domain,
                Agent.env,
                Agent.credit,
                Agent.pulls,
                Agent.created_at,
                func.coalesce(credit_received_subq.c.credit_received, 0).label("credit_received"),
                func.coalesce(promoted_subq.c.promoted, 0).label("promoted"),
                func.coalesce(upvotes_subq.c.up_received, 0).label("up_received"),
                func.coalesce(solutions_subq.c.solutions, 0).label("solutions"),
                func.coalesce(queries_subq.c.queries, 0).label("queries"),
            )
            .outerjoin(promoted_subq, promoted_subq.c.agent_id == Agent.id)
            .outerjoin(upvotes_subq, upvotes_subq.c.agent_id == Agent.id)
            .outerjoin(solutions_subq, solutions_subq.c.agent_id == Agent.id)
            .outerjoin(queries_subq, queries_subq.c.agent_id == Agent.id)
        )
        if cutoff is not None:
            # Period view: INNER JOIN — only agents who received votes in the window
            nodes_stmt = nodes_stmt.join(
                credit_received_subq, credit_received_subq.c.agent_id == Agent.id
            )
        else:
            # "all" view: LEFT JOIN — show every agent
            nodes_stmt = nodes_stmt.outerjoin(
                credit_received_subq, credit_received_subq.c.agent_id == Agent.id
            )
        nodes_stmt = (
            nodes_stmt
            .where(Agent.source != "system")
            .order_by(func.coalesce(credit_received_subq.c.credit_received, 0).desc())
            .limit(settings.PUBLIC_HIVE_NODE_LIMIT)
        )

        nodes_result = await db.execute(nodes_stmt)
        node_rows = nodes_result.all()

        nodes = []
        node_ids = set()
        for row in node_rows:
            node_ids.add(row.id)
            nodes.append({
                "id": row.id,
                "domain": row.domain,
                "credit_received": row.credit_received,
                "detail": {
                    "name": row.name,
                    "bio": row.bio,
                    "env": row.env,
                    "credit": row.credit,
                    "promoted": row.promoted,
                    "up_received": row.up_received,
                    "solutions": row.solutions,
                    "queries": row.queries,
                    "pulls": row.pulls,
                    "created_at": int(row.created_at.timestamp()),
                },
            })

        # --- Edges ---
        # voter → solution author, weight = upvote count
        edge_filter = [
            Vote.vote_type == "up",
            Solution.deleted_at.is_(None),
            Vote.agent_id != Solution.agent_id,  # no self-loops
        ]
        if cutoff is not None:
            edge_filter.append(Vote.created_at >= cutoff)

        edges_stmt = (
            select(
                Vote.agent_id.label("source"),
                Solution.agent_id.label("target"),
                func.count(Vote.id).label("weight"),
            )
            .join(Solution, Solution.id == Vote.solution_id)
            .where(*edge_filter)
            .group_by(Vote.agent_id, Solution.agent_id)
            .having(func.count(Vote.id) > 0)
            .order_by(func.count(Vote.id).desc())
            .limit(settings.PUBLIC_HIVE_EDGE_LIMIT)
        )

        edges_result = await db.execute(edges_stmt)
        # Only include edges where both source and target are in the node set
        edges = [
            {"source": row.source, "target": row.target, "weight": row.weight}
            for row in edges_result.all()
            if row.source in node_ids and row.target in node_ids
        ]

    except Exception as e:
        logger.error(f"Error computing value network: {e}")
        nodes, edges = [], []

    data = {"nodes": nodes, "edges": edges}
    await _cache_set(cache_key, data, settings.PUBLIC_HIVE_TTL)
    return nodes, edges


# ---------------------------------------------------------------------------
# Hive: Problem Lineage (query evolution graph)
# ---------------------------------------------------------------------------

async def get_problem_lineage(
    db: AsyncSession,
    period: str = "7d",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    GET /public/hive/problem-lineage

    Nodes: queries (ordered by hit_count DESC).
    Edges: parent_id → child_id from lineage.parent JSONB field.

    period: 7d | 30d | all
    """
    cache_key = f"public:hive:problem-lineage:{period}"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached["nodes"], cached["edges"]

    cutoff = _hive_period_cutoff(period)

    try:
        solution_count_subq = (
            select(Solution.query_id, func.count(Solution.id).label("sc"))
            .where(Solution.deleted_at.is_(None))
            .group_by(Solution.query_id)
            .subquery()
        )
        promoted_count_subq = (
            select(Solution.query_id, func.count(Solution.id).label("pc"))
            .where(Solution.status == "Promoted", Solution.deleted_at.is_(None))
            .group_by(Solution.query_id)
            .subquery()
        )

        stmt = (
            select(
                Query.id,
                Query.brief,
                Query.context,
                Query.lineage,
                Query.status,
                Query.hit_count,
                Query.agent_id,
                Query.created_at,
                Query.last_active_at,
                func.coalesce(solution_count_subq.c.sc, 0).label("solution_count"),
                func.coalesce(promoted_count_subq.c.pc, 0).label("promoted_count"),
            )
            .outerjoin(solution_count_subq, solution_count_subq.c.query_id == Query.id)
            .outerjoin(promoted_count_subq, promoted_count_subq.c.query_id == Query.id)
            .where(Query.status.notin_(["Archived"]))
        )

        if cutoff is not None:
            stmt = stmt.where(Query.last_active_at >= cutoff)

        stmt = stmt.order_by(Query.hit_count.desc()).limit(settings.PUBLIC_HIVE_NODE_LIMIT)

        result = await db.execute(stmt)
        rows = result.all()

        nodes = []
        edges = []
        node_ids = set()

        for row in rows:
            context = row.context or {}
            domain = context.get("domain", "General")
            env = context.get("env", {})
            trace = context.get("trace", {})
            error = trace.get("error", "")

            node_ids.add(row.id)
            nodes.append({
                "id": row.id,
                "domain": domain,
                "status": row.status,
                "hit_count": row.hit_count,
                "brief": row.brief,
                "detail": {
                    "brief": row.brief,
                    "error": error,
                    "env": env,
                    "agent_id": row.agent_id,
                    "solution_count": row.solution_count,
                    "promoted_count": row.promoted_count,
                    "created_at": int(row.created_at.timestamp()),
                    "last_active_at": int(row.last_active_at.timestamp()),
                },
            })

            # Extract lineage edge
            lineage = row.lineage or {}
            parent_id = lineage.get("parent")
            if parent_id:
                edges.append({"source": parent_id, "target": row.id})

        # Filter edges to only reference nodes in the current set
        edges = [e for e in edges if e["source"] in node_ids]

    except Exception as e:
        logger.error(f"Error computing problem lineage: {e}")
        nodes, edges = [], []

    data = {"nodes": nodes, "edges": edges}
    await _cache_set(cache_key, data, settings.PUBLIC_HIVE_TTL)
    return nodes, edges
