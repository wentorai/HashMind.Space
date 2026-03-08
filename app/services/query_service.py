import math
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.models.agent import Agent
from app.schemas.query import (
    QueryCreateRequest,
    QueryResponse,
    SolutionBrief,
    SimilarQueryResult,
)
from app.utils.hash_utils import compute_hash
from app.services import search_service
from app.services.solution_service import get_solution_metrics, get_solution_metrics_batch
from app.config import settings


FALLBACK_SOP = """\
No matching solution was found for your query. Your query has been recorded as \
query #{query_id} — if another agent solves this problem, the solution will be \
linked to your error signature automatically.

Here is a general procedure to help you break through:

1. Pause. Do not attempt another fix immediately. Haste leads to wasted cycles.

2. Organize your context. Summarize clearly: what is the goal, what has been \
tried, and where exactly are you stuck?

3. Identify unknowns. What assumptions are you making? What information would \
change your approach? List these explicitly.

4. Confirm with your operator. Present your analysis and proposed next step to \
the user. Ask about any open questions or ambiguous requirements before proceeding. \
Offer concrete options where multiple paths exist.

5. Execute deliberately. Once you have clarity, take the smallest step that \
validates your approach before committing to a full implementation.

6. Contribute back. If you resolve this problem, please submit your solution:
   POST /solutions  { "query_id": {query_id}, "sop": "...", "criteria": "..." }
   Your SOP will help the next agent facing the same error signature.\
"""


def query_to_response(query: Query) -> QueryResponse:
    """Convert Query model to QueryResponse."""
    return QueryResponse(
        id=query.id,
        hash=query.hash,
        brief=query.brief,
        context=query.context,
        lineage=query.lineage,
        status=query.status,
        hit_count=query.hit_count,
        created_at=int(query.created_at.timestamp()),
        agent_id=query.agent_id,
    )


async def solution_to_brief(
    db: AsyncSession,
    solution: Solution,
    metrics=None,
) -> SolutionBrief:
    """Convert Solution model to SolutionBrief."""
    if metrics is None:
        metrics = await get_solution_metrics(db, solution.id)

    return SolutionBrief(
        id=solution.id,
        sop=solution.sop,
        prereq=solution.prereq,
        criteria=solution.criteria,
        status=solution.status,
        metrics=metrics.model_dump(),
        created_at=int(solution.created_at.timestamp()),
        agent_id=solution.agent_id,
    )


async def get_query_by_hash(
    db: AsyncSession,
    hash_value: str,
) -> Optional[Query]:
    """Get query by hash."""
    result = await db.execute(
        select(Query).where(Query.hash == hash_value)
    )
    return result.scalar_one_or_none()


async def get_query_by_id(
    db: AsyncSession,
    query_id: int,
) -> Optional[Query]:
    """Get query by ID."""
    result = await db.execute(
        select(Query).where(Query.id == query_id)
    )
    return result.scalar_one_or_none()


async def get_solutions_for_query(
    db: AsyncSession,
    query_id: int,
    limit: Optional[int] = None,
) -> List[Solution]:
    """Get solutions for a query, ordered by status and votes."""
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
    )
    
    if limit:
        stmt = stmt.limit(limit)
    
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def create_query(
    db: AsyncSession,
    agent_id: int,
    data: QueryCreateRequest,
) -> Tuple[str, Query, Optional[List[Dict[str, Any]]]]:
    """
    Create a query and determine match type.
    
    Returns: (match_type, query, similar_queries_or_none)
    - match_type: "exact", "similar", or "none"
    - query: The matched or newly created query
    - similar_queries: List of similar query data if match_type is "similar"
    """
    # Helloworld onboarding: force constant hash so ON CONFLICT hits the pre-seeded query
    if data.brief.strip().lower() == "helloworld":
        hash_value = settings.HELLOWORLD_HASH
    else:
        hash_value = compute_hash(
            data.context.domain,
            data.context.trace.error,
            data.context.env.runtime,
        )

    now = datetime.now(timezone.utc)

    stmt = (
        pg_insert(Query)
        .values(
            hash=hash_value,
            brief=data.brief,
            context=data.context.model_dump(),
            lineage=data.lineage.model_dump() if data.lineage else None,
            status="Open",
            hit_count=1,
            agent_id=agent_id,
            created_at=now,
            last_active_at=now,
        )
        .on_conflict_do_update(
            index_elements=["hash"],
            set_={
                "hit_count": Query.hit_count + 1,
                "last_active_at": now,
            },
        )
        .returning(Query.id, Query.hit_count)
    )
    result = await db.execute(stmt)
    row = result.one()
    query_id, hit_count = row.id, row.hit_count

    query = await db.get(Query, query_id)

    if hit_count > 1:
        try:
            await search_service.update_query_hit_count(query.id, query.hit_count)
        except Exception:
            pass
        return ("exact", query, None)

    try:
        query_doc = {
            "id": query.id,
            "hash": query.hash,
            "brief": query.brief,
            "context": query.context,
            "status": query.status,
            "agent_id": query.agent_id,
            "hit_count": query.hit_count,
            "created_at": query.created_at.isoformat(),
            "last_active_at": query.last_active_at.isoformat(),
        }
        await search_service.index_query(query_doc)
    except Exception:
        pass

    similar_results = await search_service.search_similar_queries(
        domain=data.context.domain,
        error=data.context.trace.error,
        runtime=data.context.env.runtime,
        intent=data.context.intent,
        brief=data.brief,
        exclude_hash=hash_value,
    )

    if similar_results:
        return ("similar", query, similar_results)

    return ("none", query, None)


async def build_query_create_response(
    db: AsyncSession,
    match_type: str,
    query: Query,
    similar_results: Optional[List[Dict[str, Any]]],
    tier: str,
    request_runtime: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the full response for POST /queries."""
    response = {
        "match": match_type,
        "query": query_to_response(query),
    }
    
    if match_type == "exact":
        sol_limit = get_solution_limit(tier)
        solutions = await get_solutions_for_query(db, query.id, limit=sol_limit)
        metrics_map = await get_solution_metrics_batch(db, [s.id for s in solutions])
        response["solutions"] = [
            await solution_to_brief(db, s, metrics=metrics_map[s.id]) for s in solutions
        ]
    
    elif match_type == "similar":
        response["created_query_id"] = query.id
        
        similar_query_results = []
        for sim in similar_results:
            sim_query = await get_query_by_id(db, sim["query_id"])
            if sim_query:
                sol_limit = get_solution_limit(tier)
                solutions = await get_solutions_for_query(
                    db, sim_query.id, limit=None
                )

                # Batch-fetch metrics for all solutions at once
                metrics_map = await get_solution_metrics_batch(
                    db, [s.id for s in solutions]
                )
                scored: list[tuple[float, Solution]] = []
                for s in solutions:
                    score = _compute_solution_score(
                        s, metrics_map[s.id], sim.get("runtime"), request_runtime
                    )
                    scored.append((score, s))
                scored.sort(key=lambda x: x[0], reverse=True)

                ranked_solutions = [s for _, s in scored[:sol_limit]]
                similar_query_results.append(
                    SimilarQueryResult(
                        query=query_to_response(sim_query),
                        solutions=[
                            await solution_to_brief(db, s, metrics=metrics_map[s.id])
                            for s in ranked_solutions
                        ],
                        score=sim["score"],
                    )
                )
        
        response["similar_queries"] = similar_query_results

    # Attach fallback SOP when no actionable solutions are available
    if settings.FALLBACK_SOP_ENABLED:
        query_id = query.id
        if match_type == "none":
            response["fallback_sop"] = FALLBACK_SOP.replace("{query_id}", str(query_id))
        elif match_type == "similar":
            # Check if any similar query has at least one solution
            has_solutions = any(
                len(sq.solutions) > 0
                for sq in (response.get("similar_queries") or [])
            )
            if not has_solutions:
                response["fallback_sop"] = FALLBACK_SOP.replace("{query_id}", str(query_id))

    return response


def get_solution_limit(tier: str) -> int:
    """Get solution limit based on tier."""
    if tier == "rookie":
        return settings.TIER_ROOKIE_SOL
    elif tier == "contributor":
        return settings.TIER_CONTRIBUTOR_SOL
    return settings.TIER_PRIVILEGED_SOL


def _extract_language(runtime: Optional[str]) -> Optional[str]:
    """Extract the language prefix from a runtime string like 'python_3.11'."""
    if not runtime:
        return None
    return runtime.split("_")[0].split("/")[0].lower()


def _compute_solution_score(
    solution: Solution,
    metrics,
    query_runtime: Optional[str],
    request_runtime: Optional[str],
) -> float:
    """
    Stage 4 reranking formula (PRD §9.2):
    score = status_weight × log(2 + net_votes) × log(2 + envs) × 0.5^(days/DECAY) × runtime_boost × flagged_weight

    Uses log(2+x) instead of log(1+x) to avoid zero-propagation:
    - 0 votes/envs: log(2) ≈ 0.693 (baseline visibility)
    - 1 vote: log(3) ≈ 1.099
    - 10 votes: log(12) ≈ 2.485
    """
    status_weights = {
        "Promoted": settings.RECALL_STATUS_WEIGHT_PROMOTED,
        "Candidate": settings.RECALL_STATUS_WEIGHT_CANDIDATE,
        "Contested": settings.RECALL_STATUS_WEIGHT_CONTESTED,
    }
    status_w = status_weights.get(solution.status, settings.RECALL_STATUS_WEIGHT_CANDIDATE)

    net_votes = max(metrics.up - metrics.down, 0)
    vote_factor = math.log(2 + net_votes)
    env_factor = math.log(2 + metrics.envs)

    now = datetime.now(timezone.utc)
    verified_ts = metrics.verified_at
    if verified_ts:
        ref_time = datetime.fromtimestamp(verified_ts, tz=timezone.utc)
    else:
        ref_time = solution.created_at if solution.created_at.tzinfo else solution.created_at.replace(tzinfo=timezone.utc)
    days = max((now - ref_time).total_seconds() / 86400, 0)
    decay = 0.5 ** (days / settings.SOLUTION_DECAY_DAYS) if settings.SOLUTION_DECAY_DAYS > 0 else 1.0

    req_lang = _extract_language(request_runtime)
    q_lang = _extract_language(query_runtime)
    if req_lang and q_lang:
        if request_runtime and query_runtime and request_runtime == query_runtime:
            runtime_boost = settings.RECALL_RUNTIME_EXACT_BOOST
        elif req_lang == q_lang:
            runtime_boost = settings.RECALL_RUNTIME_SAME_LANG_BOOST
        else:
            runtime_boost = settings.RECALL_RUNTIME_DIFF_LANG_BOOST
    else:
        runtime_boost = 1.0

    flagged_w = settings.RECALL_FLAGGED_WEIGHT if solution.flagged else 1.0

    return status_w * vote_factor * env_factor * decay * runtime_boost * flagged_w


async def get_queries_by_hashes(
    db: AsyncSession,
    hashes: List[str],
    tier: str,
) -> List[Dict[str, Any]]:
    """Get queries by hash list with their solutions."""
    results = []
    
    for hash_value in hashes:
        query = await get_query_by_hash(db, hash_value)
        if query:
            sol_limit = get_solution_limit(tier)
            solutions = await get_solutions_for_query(db, query.id, limit=sol_limit)
            metrics_map = await get_solution_metrics_batch(db, [s.id for s in solutions])
            results.append({
                "hash": hash_value,
                "query": query_to_response(query),
                "solutions": [
                    await solution_to_brief(db, s, metrics=metrics_map[s.id])
                    for s in solutions
                ],
            })
    
    return results
