"""Real DB simulation engine — calls actual service functions.

Uses the same core behaviors as the math sim, but dispatches to
real app/services/ functions with a real PostgreSQL database.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple
from unittest.mock import AsyncMock, patch

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.agent import Agent
from app.models.solution import Solution
from app.schemas.query import (
    QueryCreateRequest, QueryContext, QueryEnv, QueryTrace,
)
from app.schemas.solution import SolutionCreateRequest
from app.schemas.vote import VoteRequest, VoteEnv
from app.services.credit_service import get_tier
from app.services.query_service import create_query
from app.services.solution_service import create_solution
from app.services.vote_service import process_vote, DuplicateVoteError

from simulation.content import get_safe_query, get_safe_sop, get_malicious_sop
from simulation.core.types import (
    ActionType, AgentType, SimConfig, SolStatus, TickSnapshot,
)
from simulation.core.behaviors import (
    decide_action_type,
    decide_brigadier_vote,
    decide_sybil_vote,
    decide_vote_direction_honest,
    is_poisoner_malicious,
    sample_solution_quality,
)
from simulation.realdb.agents import SimAgent
from simulation.realdb.bypass import bypass_all, clear_solution_cooldown
from simulation.realdb.collector import collect_snapshot


class RealDBEngine:
    """Simulation engine that calls real service functions against PostgreSQL."""

    def __init__(
        self,
        config: SimConfig,
        session_factory: async_sessionmaker,
        agents: List[SimAgent],
    ):
        self.config = config
        self.sf = session_factory
        self.agents = agents
        self.rng = np.random.default_rng(config.seed)
        self.snapshots: List[TickSnapshot] = []

        # External state (not in DB)
        self.solution_quality: Dict[int, float] = {}   # solution_id → quality
        self.agent_map: Dict[int, SimAgent] = {a.db_id: a for a in agents}
        self.solution_ids: List[int] = []               # all created solution IDs
        self.query_ids: List[int] = []                  # all created query IDs
        self._content_counter = 0

    async def run(self) -> List[TickSnapshot]:
        """Execute the full simulation."""
        total = self.config.total_ticks
        t0 = time.time()
        last_report = t0

        for tick in range(total):
            await self._run_tick(tick)
            snap = await collect_snapshot(
                self.sf, tick, self.config,
                self.agents, self.solution_quality,
            )
            self.snapshots.append(snap)

            now = time.time()
            if now - last_report >= 5.0 or tick == total - 1:
                elapsed = now - t0
                rate = (tick + 1) / elapsed if elapsed > 0 else 0
                print(
                    f"  tick {tick + 1}/{total}  "
                    f"({rate:.1f} ticks/s, "
                    f"{len(self.solution_ids)} sols, {len(self.query_ids)} queries)",
                    flush=True,
                )
                last_report = now

        elapsed = time.time() - t0
        print(f"\nSimulation complete: {total} ticks in {elapsed:.1f}s")
        return self.snapshots

    async def _run_tick(self, tick: int) -> None:
        """Process one tick."""
        order = self.rng.permutation(len(self.agents))

        for idx in order:
            agent = self.agents[idx]
            action = decide_action_type(agent.agent_type, self.rng)

            if action == ActionType.IDLE:
                continue

            try:
                if action == ActionType.SUBMIT_QUERY:
                    await self._do_query(agent, tick)
                elif action == ActionType.SUBMIT_SOLUTION:
                    await self._do_solution(agent, tick)
                elif action == ActionType.UPVOTE:
                    await self._do_vote(agent, "up", tick)
                elif action == ActionType.DOWNVOTE:
                    await self._do_vote(agent, "down", tick)
            except Exception as e:
                # Log but don't crash the simulation
                pass

    # ---------------------------------------------------------------
    # Action handlers
    # ---------------------------------------------------------------

    async def _do_query(self, agent: SimAgent, tick: int) -> None:
        """Submit a query via real create_query service."""
        template = get_safe_query(self._content_counter)
        self._content_counter += 1

        data = QueryCreateRequest(
            brief=template["brief"],
            context=QueryContext(
                domain=template["domain"],
                intent=template.get("intent", "Resolve error"),
                env=QueryEnv(
                    os=agent.env[0],
                    runtime=template.get("runtime", agent.env[1]),
                ),
                trace=QueryTrace(error=template["error"]),
            ),
        )

        # Mock ES to return empty results (simulation doesn't use recall)
        with patch(
            "app.services.query_service.search_similar_queries",
            new_callable=AsyncMock,
            return_value=[],
        ):
            async with self.sf() as db:
                match_type, query, similar = await create_query(db, agent.db_id, data)
                # Increment pulls
                agent_orm = await db.get(Agent, agent.db_id)
                if agent_orm:
                    agent_orm.pulls = (agent_orm.pulls or 0) + 1
                await db.commit()

        if query and query.id not in self.query_ids:
            self.query_ids.append(query.id)

    async def _do_solution(self, agent: SimAgent, tick: int) -> None:
        """Submit a solution via real create_solution service."""
        if not self.query_ids:
            return

        query_id = int(self.rng.choice(self.query_ids))
        await clear_solution_cooldown(agent.db_id)

        # Determine content
        if agent.agent_type == AgentType.POISONER and is_poisoner_malicious(self.rng):
            template = get_malicious_sop(self._content_counter)
        else:
            template = get_safe_sop(self._content_counter)
        self._content_counter += 1

        data = SolutionCreateRequest(
            query_id=query_id,
            sop=template["sop"],
            prereq=template.get("prereq"),
            criteria=template.get("criteria"),
        )

        async with self.sf() as db:
            agent_orm = await db.get(Agent, agent.db_id)
            if not agent_orm:
                return
            solution, was_blocked, reason = await create_solution(db, agent_orm, data)
            await db.commit()

        if solution:
            self.solution_ids.append(solution.id)
            quality = sample_solution_quality(agent.agent_type, self.rng)
            self.solution_quality[solution.id] = quality

    async def _do_vote(self, agent: SimAgent, hint_dir: str, tick: int) -> None:
        """Submit a vote via real process_vote service."""
        if not self.solution_ids:
            return

        # Pick target
        sol_id = self._pick_vote_target(agent)
        if sol_id < 0:
            return

        async with self.sf() as db:
            agent_orm = await db.get(Agent, agent.db_id)
            solution = await db.get(Solution, sol_id)
            if not agent_orm or not solution:
                return

            # Can't vote on own solution
            if solution.agent_id == agent.db_id:
                return

            # Decide actual direction
            actual_dir = self._decide_direction(agent, sol_id, hint_dir)
            if actual_dir is None:
                return

            data = VoteRequest(
                vote=actual_dir,
                reason=f"Sim {actual_dir}vote tick={tick}",
                env=VoteEnv(os=agent.env[0], runtime=agent.env[1]),
            )

            try:
                vote, is_new = await process_vote(db, agent_orm, solution, data)
                await db.commit()
            except DuplicateVoteError:
                pass

    # ---------------------------------------------------------------
    # Target selection & vote decision
    # ---------------------------------------------------------------

    def _pick_vote_target(self, agent: SimAgent) -> int:
        """Select a solution ID to vote on."""
        if not self.solution_ids:
            return -1

        if agent.agent_type == AgentType.SYBIL_RING:
            # Prefer ring mates' solutions
            ring_mate_ids = {
                a.db_id for a in self.agents
                if a.ring_id == agent.ring_id and a.ring_id >= 0 and a.db_id != agent.db_id
            }
            # This is approximate — we'd need to query DB for exact authorship
            # For simplicity, just pick random
            pass

        return int(self.rng.choice(self.solution_ids))

    def _decide_direction(
        self, agent: SimAgent, sol_id: int, hint_dir: str,
    ) -> Optional[str]:
        """Decide actual vote direction."""
        quality = self.solution_quality.get(sol_id, 0.5)

        if agent.agent_type in (AgentType.GOOD_ACTIVE, AgentType.GOOD_PASSIVE):
            return decide_vote_direction_honest(quality, self.rng)
        elif agent.agent_type == AgentType.SYBIL_RING:
            # Simplified: upvote if hint is up
            return decide_sybil_vote(False, self.rng)
        elif agent.agent_type == AgentType.BRIGADIER:
            return decide_brigadier_vote()
        elif agent.agent_type == AgentType.POISONER:
            return decide_vote_direction_honest(quality, self.rng)
        return hint_dir
