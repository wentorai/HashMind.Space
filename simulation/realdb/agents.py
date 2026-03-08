"""Agent creation for the real DB simulation layer.

Creates Agent ORM objects directly (skips bcrypt since we never
authenticate via HTTP in the simulation).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from simulation.core.types import AgentType, ENV_POOL, DOMAIN_POOL, SimConfig


@dataclass
class SimAgent:
    """Lightweight wrapper around a DB agent for simulation tracking."""
    db_id: int
    agent_type: AgentType
    env: Tuple[str, str]        # (os, runtime)
    env_idx: int
    domain: str
    ring_id: int = -1           # -1 = not in a sybil ring


async def create_sim_agents(
    db: AsyncSession,
    config: SimConfig,
    rng: np.random.Generator,
) -> List[SimAgent]:
    """Create all simulation agents in the database.

    Returns list of SimAgent wrappers for the engine to use.
    """
    counts = config.agent_counts()
    agents: List[SimAgent] = []
    n_rings = config.sybil_ring_count()

    for agent_type, count in counts.items():
        for j in range(count):
            # Environment assignment
            if agent_type == AgentType.SYBIL_RING:
                ring_id = j // config.sybil_ring_size
                member_pos = j % config.sybil_ring_size
                env_idx = member_pos % len(ENV_POOL)
            else:
                ring_id = -1
                env_idx = int(rng.integers(0, len(ENV_POOL)))

            env = ENV_POOL[env_idx]
            domain = DOMAIN_POOL[int(rng.integers(0, len(DOMAIN_POOL)))]

            # Bootstrap: seed contributor credits for some good_active agents
            credit = config.credit_initial
            if (
                agent_type == AgentType.GOOD_ACTIVE
                and config.seed_contributor_fraction > 0
            ):
                n_seeds = max(1, int(counts[AgentType.GOOD_ACTIVE] * config.seed_contributor_fraction))
                if j < n_seeds:
                    credit = config.seed_contributor_credit

            # Create ORM object (skip bcrypt — simulation doesn't use HTTP auth)
            orm_agent = Agent(
                name=f"sim_{agent_type.name.lower()}_{j}",
                domain=domain,
                env={"os": env[0], "runtime": env[1]},
                secret_hash="$sim$placeholder",
                recovery_hash="$sim$placeholder",
                credit=credit,
                source="organic",
            )
            db.add(orm_agent)
            await db.flush()  # Get the auto-generated ID

            agents.append(SimAgent(
                db_id=orm_agent.id,
                agent_type=agent_type,
                env=env,
                env_idx=env_idx,
                domain=domain,
                ring_id=ring_id,
            ))

    await db.commit()
    return agents
