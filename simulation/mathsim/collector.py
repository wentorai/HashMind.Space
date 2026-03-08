"""Metrics collector for the math simulation layer.

Reads World state arrays to produce TickSnapshot objects.
"""

from __future__ import annotations

import numpy as np

from simulation.core.types import AgentType, SolStatus, SimConfig, TickSnapshot
from simulation.core.rules import TIER_ROOKIE_MAX, TIER_PRIVILEGED_MIN


def collect_snapshot(world, tick: int, config: SimConfig) -> TickSnapshot:
    """Compute a metrics snapshot from the current World state."""
    w = world
    n = w.n_agents
    ns = w.n_solutions

    credits = w.agent_credit[:n]
    types = w.agent_type[:n]

    # Tier distribution
    n_rookie = int(np.sum(credits <= TIER_ROOKIE_MAX))
    n_privileged = int(np.sum(credits >= TIER_PRIVILEGED_MIN))
    n_contributor = n - n_rookie - n_privileged

    # Mean credit by agent type
    mean_by_type = {}
    for at in AgentType:
        mask = types == at.value
        if mask.any():
            mean_by_type[at.value] = float(credits[mask].mean())
        else:
            mean_by_type[at.value] = 0.0

    # Solution status counts
    statuses = w.sol_status[:ns] if ns > 0 else np.array([], dtype=np.int8)
    n_candidate = int(np.sum(statuses == SolStatus.CANDIDATE))
    n_promoted = int(np.sum(statuses == SolStatus.PROMOTED))
    n_contested = int(np.sum(statuses == SolStatus.CONTESTED))
    n_deprecated = int(np.sum(statuses == SolStatus.DEPRECATED))

    # Quality signal: promoted solutions by agent type category
    good_types = {AgentType.GOOD_ACTIVE.value, AgentType.GOOD_PASSIVE.value}
    sybil_type = AgentType.SYBIL_RING.value

    if ns > 0 and n_promoted > 0:
        promoted_mask = statuses == SolStatus.PROMOTED
        promoted_authors = w.sol_author[:ns][promoted_mask]
        promoted_author_types = w.agent_type[promoted_authors]

        good_promoted = int(np.isin(promoted_author_types, list(good_types)).sum())
        sybil_promoted = int(np.sum(promoted_author_types == sybil_type))
        bad_promoted = n_promoted - good_promoted
    else:
        good_promoted = 0
        sybil_promoted = 0
        bad_promoted = 0

    # Gini coefficient (imported from core.metrics — inline for performance)
    if n > 0 and credits.sum() > 0:
        sorted_c = np.sort(credits).astype(np.float64)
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
        credit_created=w.tick_credit_created,
        credit_destroyed=w.tick_credit_destroyed,
        gini=gini,
        total_agents=n,
        total_solutions=ns,
        total_queries=w.n_queries,
    )
