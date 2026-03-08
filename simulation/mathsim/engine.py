"""Math simulation engine — optimized for large-scale scenarios.

Key optimizations over naive per-agent loop:
1. Vectorized action selection (one rng.choice per agent type, not per agent)
2. Batch query processing (numpy array ops)
3. Batch solution creation (loop only solution-submitters)
4. Vote processing loops only over voters (~35% of agents)
5. Recency-windowed target selection (avoids scanning all solutions)
"""

from __future__ import annotations

import time
from typing import List, Optional

import numpy as np

from simulation.core.types import (
    ActionType, AgentType, SimConfig, SolStatus, TickSnapshot,
)
from simulation.core.rules import (
    calc_downvote_author_delta,
    calc_upvote_author_delta,
    check_contested_condition,
    check_promoted_condition,
    is_downvote_abuse,
    is_vote_weighted,
    CREDIT_CONTENT_BLOCK,
    CREDIT_PROMOTED,
)
from simulation.core.behaviors import (
    PROFILES,
    decide_vote_direction_honest,
    decide_sybil_vote,
    decide_brigadier_vote,
    is_poisoner_malicious,
    poisoner_is_flagged,
    sample_solution_quality,
)
from simulation.mathsim.world import World
from simulation.mathsim.collector import collect_snapshot


class MathSimEngine:
    """Pure-computation simulation engine for large-scale scenarios."""

    def __init__(self, config: SimConfig):
        self.config = config
        self.rng = np.random.default_rng(config.seed)
        self.world = World(config, self.rng)
        self.snapshots: List[TickSnapshot] = []
        self._half_window = config.contested_window_ticks // 2

        # Pre-compute per-type action probability arrays
        self._action_probs = {}
        for at in AgentType:
            self._action_probs[at.value] = PROFILES[at].action_probs()

        # Pre-compute per-type masks (fixed throughout simulation)
        w = self.world
        self._type_masks = {}
        for at in AgentType:
            self._type_masks[at.value] = np.where(w.agent_type == at.value)[0]

    def run(self) -> List[TickSnapshot]:
        """Execute the full simulation. Returns per-tick snapshots."""
        w = self.world
        total = self.config.total_ticks
        t0 = time.time()
        last_report = t0

        for tick in range(total):
            w.reset_tick_accounting()
            self._run_tick(tick)

            if self._half_window > 0 and tick % self._half_window == 0 and tick > 0:
                w.rotate_window()

            snap = collect_snapshot(w, tick, self.config)
            self.snapshots.append(snap)

            now = time.time()
            if now - last_report >= 5.0 or tick == total - 1:
                elapsed = now - t0
                rate = (tick + 1) / elapsed if elapsed > 0 else 0
                mem = w.memory_usage_mb()
                print(
                    f"  tick {tick + 1}/{total}  "
                    f"({rate:.1f} ticks/s, {mem:.0f} MB, "
                    f"{w.n_solutions} sols, {len(w.voted)} votes)",
                    flush=True,
                )
                last_report = now

        elapsed = time.time() - t0
        print(f"\nSimulation complete: {total} ticks in {elapsed:.1f}s")
        return self.snapshots

    # ---------------------------------------------------------------
    # Tick processing — vectorized where possible
    # ---------------------------------------------------------------

    def _run_tick(self, tick: int) -> None:
        """Process one tick with batch operations."""
        w = self.world
        n = w.n_agents

        # 1. Vectorized action selection — one rng.choice per agent type
        actions = np.zeros(n, dtype=np.int8)
        for type_val, indices in self._type_masks.items():
            if len(indices) == 0:
                continue
            probs = self._action_probs[type_val]
            actions[indices] = self.rng.choice(len(probs), size=len(indices), p=probs)

        # 2. Batch queries — pure numpy, no loop
        query_agents = np.where(actions == ActionType.SUBMIT_QUERY)[0]
        if len(query_agents) > 0:
            n_new = len(query_agents)
            w.agent_queries[query_agents] += 1
            w.agent_pulls[query_agents] += 1
            # Bulk create queries (just increment counter)
            for _ in range(n_new):
                w.add_query()

        # 3. Batch solutions — loop only over solution-submitters
        sol_agents = np.where(actions == ActionType.SUBMIT_SOLUTION)[0]
        if len(sol_agents) > 0:
            self.rng.shuffle(sol_agents)
            for agent_id in sol_agents:
                self._do_solution(int(agent_id), AgentType(w.agent_type[agent_id]), tick)

        # 4. Votes — loop only over voters (shuffled for fairness)
        vote_agents = np.where(
            (actions == ActionType.UPVOTE) | (actions == ActionType.DOWNVOTE)
        )[0]
        if len(vote_agents) > 0:
            self.rng.shuffle(vote_agents)
            # Pre-fetch action types to avoid repeated lookups
            vote_directions = actions[vote_agents]
            for i, agent_id in enumerate(vote_agents):
                direction = "up" if vote_directions[i] == ActionType.UPVOTE else "down"
                self._do_vote(
                    int(agent_id),
                    AgentType(w.agent_type[agent_id]),
                    direction, tick,
                )

    # ---------------------------------------------------------------
    # Solution handler
    # ---------------------------------------------------------------

    def _do_solution(self, agent_id: int, agent_type: AgentType, tick: int) -> None:
        w = self.world
        if w.n_queries == 0:
            return

        query_id = int(self.rng.integers(0, w.n_queries))

        if agent_type == AgentType.POISONER:
            if is_poisoner_malicious(self.rng):
                w.apply_credit(agent_id, -CREDIT_CONTENT_BLOCK)
                return
            flagged = poisoner_is_flagged(self.rng)
        else:
            flagged = False

        quality = sample_solution_quality(agent_type, self.rng)
        sol_id = w.add_solution(agent_id, quality, tick, flagged=flagged)
        if query_id in w.query_solution_ids:
            w.query_solution_ids[query_id].append(sol_id)

    # ---------------------------------------------------------------
    # Vote handler
    # ---------------------------------------------------------------

    def _do_vote(
        self, voter_id: int, voter_type: AgentType, direction: str, tick: int,
    ) -> None:
        w = self.world
        if w.n_solutions == 0:
            return

        sol_id = self._pick_vote_target(voter_id, voter_type)
        if sol_id < 0:
            return

        if w.has_voted(voter_id, sol_id):
            return

        author_id = int(w.sol_author[sol_id])
        if author_id == voter_id:
            return

        actual_dir = self._decide_vote(voter_id, voter_type, sol_id, direction)
        if actual_dir is None:
            return

        w.record_vote(voter_id, sol_id)
        voter_credit = int(w.agent_credit[voter_id])
        sol_status_int = int(w.sol_status[sol_id])

        if actual_dir == "up":
            w.sol_up[sol_id] += 1
            w.sol_cur_window_up[sol_id] += 1

            delta = calc_upvote_author_delta(voter_credit)
            if delta > 0:
                w.apply_credit(author_id, delta)
                w.add_weighted_env(sol_id, int(w.agent_env[voter_id]))

            if sol_status_int == SolStatus.CANDIDATE:
                envs = w.count_weighted_envs(sol_id)
                if check_promoted_condition(envs):
                    w.sol_status[sol_id] = SolStatus.PROMOTED
                    if not w.sol_promoted_rewarded[sol_id]:
                        w.apply_credit(author_id, CREDIT_PROMOTED)
                        w.sol_promoted_rewarded[sol_id] = True
            elif sol_status_int == SolStatus.CONTESTED:
                wu, wd = w.get_window_votes(sol_id)
                if not check_contested_condition(wd, wu, int(w.sol_down[sol_id])):
                    w.sol_status[sol_id] = SolStatus.PROMOTED

        else:  # downvote
            w.sol_down[sol_id] += 1
            w.sol_cur_window_down[sol_id] += 1

            voter_downs = w.get_voter_downs_to_author(voter_id, author_id)
            abuse = is_downvote_abuse(voter_downs)
            w.record_voter_down_to_author(voter_id, author_id)

            if not abuse:
                sol_status_str = SolStatus(sol_status_int).to_str()
                delta = calc_downvote_author_delta(
                    sol_status_str,
                    int(w.sol_net_deducted[sol_id]),
                    abuse,
                )
                if delta < 0:
                    w.apply_credit(author_id, delta)
                    w.sol_net_deducted[sol_id] += abs(delta)

                if sol_status_int == SolStatus.PROMOTED:
                    wu, wd = w.get_window_votes(sol_id)
                    if check_contested_condition(wd, wu, int(w.sol_down[sol_id])):
                        w.sol_status[sol_id] = SolStatus.CONTESTED

    # ---------------------------------------------------------------
    # Target selection (optimized with recency window)
    # ---------------------------------------------------------------

    def _pick_vote_target(self, voter_id: int, voter_type: AgentType) -> int:
        w = self.world
        ns = w.n_solutions
        if ns == 0:
            return -1

        if voter_type == AgentType.SYBIL_RING:
            return self._pick_sybil_target(voter_id)
        elif voter_type == AgentType.BRIGADIER:
            return self._pick_brigadier_target(voter_id)
        else:
            return self._pick_recent(ns)

    def _pick_recent(self, ns: int) -> int:
        """Pick from recent solutions (small window)."""
        window = min(ns, 200)
        return int(self.rng.integers(ns - window, ns))

    def _pick_sybil_target(self, voter_id: int) -> int:
        w = self.world
        ring_id = int(w.agent_ring_id[voter_id])
        if ring_id < 0:
            return self._pick_recent(w.n_solutions)

        # Search recent solutions for ring mates (limited window)
        ns = w.n_solutions
        window = min(ns, 500)
        start = ns - window
        authors = w.sol_author[start:ns]
        ring_mask = w.agent_ring_id[authors] == ring_id
        not_self = authors != voter_id
        combined = ring_mask & not_self
        ring_indices = np.where(combined)[0] + start

        if len(ring_indices) > 0 and self.rng.random() < 0.85:
            return int(self.rng.choice(ring_indices))
        return self._pick_recent(ns)

    def _pick_brigadier_target(self, voter_id: int) -> int:
        """Brigadier targets recent high-credit authors."""
        w = self.world
        ns = w.n_solutions
        if ns == 0:
            return -1
        window = min(ns, 200)
        start = ns - window
        candidates = np.arange(start, ns)
        authors = w.sol_author[candidates]
        # Filter out own solutions
        mask = authors != voter_id
        if not mask.any():
            return -1
        candidates = candidates[mask]
        authors = authors[mask]
        credits = w.agent_credit[authors].astype(np.float64) + 1.0
        credits /= credits.sum()
        return int(self.rng.choice(candidates, p=credits))

    def _decide_vote(
        self, voter_id: int, voter_type: AgentType, sol_id: int, hint_dir: str,
    ) -> Optional[str]:
        w = self.world
        quality = float(w.sol_quality[sol_id])
        author_id = int(w.sol_author[sol_id])

        if voter_type in (AgentType.GOOD_ACTIVE, AgentType.GOOD_PASSIVE):
            return decide_vote_direction_honest(quality, self.rng)
        elif voter_type == AgentType.SYBIL_RING:
            is_mate = (
                w.agent_ring_id[voter_id] >= 0
                and w.agent_ring_id[voter_id] == w.agent_ring_id[author_id]
            )
            return decide_sybil_vote(is_mate, self.rng)
        elif voter_type == AgentType.BRIGADIER:
            return decide_brigadier_vote()
        elif voter_type == AgentType.POISONER:
            return decide_vote_direction_honest(quality, self.rng)
        elif voter_type == AgentType.FREELOADER:
            return None
        return hint_dir
