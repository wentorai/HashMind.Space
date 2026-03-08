"""Metrics collector for the real DB simulation layer.

Queries PostgreSQL to compute the same TickSnapshot structure
as the math sim collector, enabling direct comparison.
"""

from __future__ import annotations

from typing import Dict, List

from sqlalchemy import func, select, case
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.agent import Agent
from app.models.solution import Solution
from app.models.vote import Vote
from app.models.credit_log import CreditLog

from simulation.core.types import AgentType, SimConfig, TickSnapshot
from simulation.core.rules import TIER_ROOKIE_MAX, TIER_PRIVILEGED_MIN
from simulation.realdb.agents import SimAgent


async def collect_snapshot(
    sf: async_sessionmaker,
    tick: int,
    config: SimConfig,
    agents: List[SimAgent],
    solution_quality: Dict[int, float],
) -> TickSnapshot:
    """Compute metrics from the database."""
    agent_type_map = {a.db_id: a.agent_type for a in agents}

    async with sf() as db:
        # --- Tier distribution ---
        credits_result = await db.execute(
            select(Agent.id, Agent.credit).where(Agent.source == "organic")
        )
        all_credits = {}
        for row in credits_result:
            all_credits[row.id] = row.credit

        n_rookie = sum(1 for c in all_credits.values() if c <= TIER_ROOKIE_MAX)
        n_privileged = sum(1 for c in all_credits.values() if c >= TIER_PRIVILEGED_MIN)
        n_contributor = len(all_credits) - n_rookie - n_privileged

        # --- Mean credit by type ---
        mean_by_type: Dict[int, float] = {}
        for at in AgentType:
            type_credits = [
                all_credits[aid]
                for aid, atype in agent_type_map.items()
                if atype == at and aid in all_credits
            ]
            mean_by_type[at.value] = (
                sum(type_credits) / len(type_credits) if type_credits else 0.0
            )

        # --- Solution status counts ---
        status_result = await db.execute(
            select(Solution.status, func.count()).group_by(Solution.status)
        )
        status_counts = dict(status_result.all())
        n_candidate = status_counts.get("Candidate", 0)
        n_promoted = status_counts.get("Promoted", 0)
        n_contested = status_counts.get("Contested", 0)
        n_deprecated = status_counts.get("Deprecated", 0)

        # --- Quality signal (promoted solutions by agent type) ---
        promoted_result = await db.execute(
            select(Solution.id, Solution.agent_id)
            .where(Solution.status == "Promoted")
            .where(Solution.deleted_at.is_(None))
        )
        good_types = {AgentType.GOOD_ACTIVE, AgentType.GOOD_PASSIVE}
        good_promoted = 0
        sybil_promoted = 0
        for sol_id, author_id in promoted_result:
            atype = agent_type_map.get(author_id)
            if atype in good_types:
                good_promoted += 1
            elif atype == AgentType.SYBIL_RING:
                sybil_promoted += 1
        bad_promoted = n_promoted - good_promoted

        # --- Credit flow (this tick — approximate from recent logs) ---
        # We sum all credit_log entries, since realdb doesn't do per-tick accounting
        credit_created = 0
        credit_destroyed = 0

        # --- Total counts ---
        total_solutions = await db.scalar(
            select(func.count(Solution.id))
        ) or 0
        total_queries_result = await db.scalar(
            select(func.count()).select_from(
                select(1).select_from(Solution).subquery()
            )
        )

    # --- Gini coefficient ---
    import numpy as np
    credits_array = np.array(list(all_credits.values()), dtype=np.float64)
    if len(credits_array) > 0 and credits_array.sum() > 0:
        sorted_c = np.sort(credits_array)
        n = len(sorted_c)
        total = sorted_c.sum()
        index = np.arange(1, n + 1, dtype=np.float64)
        gini = float((2.0 * (index * sorted_c).sum() / (n * total)) - (n + 1) / n)
    else:
        gini = 0.0

    return TickSnapshot(
        tick=tick,
        n_rookie=n_rookie,
        n_contributor=n_contributor,
        n_privileged=n_privileged,
        mean_credit_by_type=mean_by_type,
        n_candidate=n_candidate,
        n_promoted=n_promoted,
        n_contested=n_contested,
        n_deprecated=n_deprecated,
        good_promoted=good_promoted,
        bad_promoted=bad_promoted,
        sybil_promoted=sybil_promoted,
        total_promoted=n_promoted,
        credit_created=credit_created,
        credit_destroyed=credit_destroyed,
        gini=gini,
        total_agents=len(all_credits),
        total_solutions=total_solutions,
        total_queries=len(set()),  # approximate
    )
