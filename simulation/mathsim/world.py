"""State management for the mathematical simulation.

Uses numpy arrays for compact, vectorized agent/solution state.
Vote tracking uses a compact hash set for duplicate detection
and per-agent sparse tracking for abuse detection.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from simulation.core.types import (
    AgentType, ENV_POOL, DOMAIN_POOL, SolStatus, SimConfig,
)
from simulation.core.rules import CREDIT_INITIAL


class World:
    """In-memory world state for the math simulation."""

    def __init__(self, config: SimConfig, rng: np.random.Generator):
        n = config.total_agents
        self.config = config
        self.n_agents = n

        # ----- Agent state (fixed size) -----
        self.agent_credit = np.full(n, config.credit_initial, dtype=np.int32)
        self.agent_type = np.zeros(n, dtype=np.int8)
        self.agent_env = np.zeros(n, dtype=np.int8)      # index into ENV_POOL
        self.agent_domain = np.zeros(n, dtype=np.int8)    # index into DOMAIN_POOL
        self.agent_ring_id = np.full(n, -1, dtype=np.int16)
        self.agent_queries = np.zeros(n, dtype=np.int32)
        self.agent_solutions = np.zeros(n, dtype=np.int32)
        self.agent_pulls = np.zeros(n, dtype=np.int32)

        # ----- Solution state (growable) -----
        est_solutions = max(n * config.total_ticks // config.solution_alloc_factor, 10000)
        self._sol_cap = est_solutions
        self.n_solutions = 0
        self.sol_author = np.zeros(est_solutions, dtype=np.int32)
        self.sol_quality = np.zeros(est_solutions, dtype=np.float32)
        self.sol_status = np.zeros(est_solutions, dtype=np.int8)
        self.sol_up = np.zeros(est_solutions, dtype=np.int32)
        self.sol_down = np.zeros(est_solutions, dtype=np.int32)
        self.sol_env_mask = np.zeros(est_solutions, dtype=np.int16)  # bitmask of weighted env indices
        self.sol_net_deducted = np.zeros(est_solutions, dtype=np.int32)
        self.sol_promoted_rewarded = np.zeros(est_solutions, dtype=np.bool_)
        self.sol_flagged = np.zeros(est_solutions, dtype=np.bool_)
        self.sol_created_tick = np.zeros(est_solutions, dtype=np.int32)
        # Contested window tracking (half-window approximation)
        self.sol_cur_window_up = np.zeros(est_solutions, dtype=np.int16)
        self.sol_cur_window_down = np.zeros(est_solutions, dtype=np.int16)
        self.sol_prev_window_up = np.zeros(est_solutions, dtype=np.int16)
        self.sol_prev_window_down = np.zeros(est_solutions, dtype=np.int16)

        # ----- Query state (minimal) -----
        self.n_queries = 0
        self.query_solution_ids: Dict[int, List[int]] = {}

        # ----- Vote tracking -----
        # Duplicate check: set of packed (voter_id, solution_id) as int64
        self.voted: Set[int] = set()
        # Abuse tracking: voter_id -> {author_id: downvote_count}
        self.voter_author_downs: Dict[int, Dict[int, int]] = defaultdict(lambda: defaultdict(int))

        # ----- Per-tick credit accounting -----
        self.tick_credit_created = 0
        self.tick_credit_destroyed = 0

        # ----- Initialize agents -----
        self._init_agents(config, rng)

    def _init_agents(self, config: SimConfig, rng: np.random.Generator) -> None:
        """Assign types, environments, domains, and sybil ring IDs."""
        counts = config.agent_counts()
        idx = 0
        for agent_type, count in counts.items():
            end = idx + count
            self.agent_type[idx:end] = agent_type.value

            # Assign environments
            if agent_type == AgentType.SYBIL_RING:
                # Sybil ring: each ring member gets a different env
                # to satisfy PROMOTE_MIN_ENVS
                n_rings = config.sybil_ring_count()
                ring_size = config.sybil_ring_size
                for i in range(count):
                    ring_id = i // ring_size
                    member_pos = i % ring_size
                    self.agent_ring_id[idx + i] = ring_id
                    # Ensure ring members have different envs
                    self.agent_env[idx + i] = member_pos % len(ENV_POOL)
            else:
                self.agent_env[idx:end] = rng.integers(0, len(ENV_POOL), size=count, dtype=np.int8)

            # Assign domains
            self.agent_domain[idx:end] = rng.integers(0, len(DOMAIN_POOL), size=count, dtype=np.int8)

            # Bootstrap: seed contributor credits for some good_active agents
            if agent_type == AgentType.GOOD_ACTIVE and config.seed_contributor_fraction > 0:
                n_seeds = max(1, int(count * config.seed_contributor_fraction))
                self.agent_credit[idx:idx + n_seeds] = config.seed_contributor_credit

            idx = end

    # -----------------------------------------------------------------
    # Solution management
    # -----------------------------------------------------------------

    def _ensure_sol_capacity(self, needed: int) -> None:
        """Grow solution arrays if needed."""
        if needed <= self._sol_cap:
            return
        new_cap = max(self._sol_cap * 2, needed)
        for attr in (
            "sol_author", "sol_quality", "sol_status", "sol_up", "sol_down",
            "sol_env_mask", "sol_net_deducted", "sol_promoted_rewarded",
            "sol_flagged", "sol_created_tick",
            "sol_cur_window_up", "sol_cur_window_down",
            "sol_prev_window_up", "sol_prev_window_down",
        ):
            old = getattr(self, attr)
            new = np.zeros(new_cap, dtype=old.dtype)
            new[:self._sol_cap] = old
            setattr(self, attr, new)
        self._sol_cap = new_cap

    def add_solution(
        self, author_id: int, quality: float, tick: int,
        flagged: bool = False,
    ) -> int:
        """Create a new solution. Returns solution index."""
        sid = self.n_solutions
        self._ensure_sol_capacity(sid + 1)
        self.sol_author[sid] = author_id
        self.sol_quality[sid] = quality
        self.sol_status[sid] = SolStatus.CANDIDATE
        self.sol_flagged[sid] = flagged
        self.sol_created_tick[sid] = tick
        self.n_solutions += 1
        self.agent_solutions[author_id] += 1
        return sid

    def add_query(self) -> int:
        """Create a new query. Returns query index."""
        qid = self.n_queries
        self.n_queries += 1
        self.query_solution_ids[qid] = []
        return qid

    # -----------------------------------------------------------------
    # Vote tracking
    # -----------------------------------------------------------------

    @staticmethod
    def _vote_key(voter: int, solution: int) -> int:
        """Pack (voter, solution) into int64 for set membership."""
        return (voter << 28) | solution  # supports up to 268M agents × 268M solutions

    def has_voted(self, voter: int, solution: int) -> bool:
        return self._vote_key(voter, solution) in self.voted

    def record_vote(self, voter: int, solution: int) -> None:
        self.voted.add(self._vote_key(voter, solution))

    def get_voter_downs_to_author(self, voter: int, author: int) -> int:
        return self.voter_author_downs[voter].get(author, 0)

    def record_voter_down_to_author(self, voter: int, author: int) -> None:
        self.voter_author_downs[voter][author] += 1

    # -----------------------------------------------------------------
    # Env mask helpers
    # -----------------------------------------------------------------

    def count_weighted_envs(self, sol_id: int) -> int:
        """Count unique environments from weighted upvotes (popcount of bitmask)."""
        return bin(self.sol_env_mask[sol_id]).count("1")

    def add_weighted_env(self, sol_id: int, env_idx: int) -> None:
        """Record an env from a weighted upvote."""
        self.sol_env_mask[sol_id] |= (1 << env_idx)

    # -----------------------------------------------------------------
    # Window management (for contested condition)
    # -----------------------------------------------------------------

    def rotate_window(self) -> None:
        """Rotate the half-window counters. Call every half-window ticks."""
        active = self.n_solutions
        self.sol_prev_window_up[:active] = self.sol_cur_window_up[:active]
        self.sol_prev_window_down[:active] = self.sol_cur_window_down[:active]
        self.sol_cur_window_up[:active] = 0
        self.sol_cur_window_down[:active] = 0

    def get_window_votes(self, sol_id: int) -> Tuple[int, int]:
        """Get (ups, downs) in the current full window."""
        ups = int(self.sol_prev_window_up[sol_id]) + int(self.sol_cur_window_up[sol_id])
        downs = int(self.sol_prev_window_down[sol_id]) + int(self.sol_cur_window_down[sol_id])
        return ups, downs

    # -----------------------------------------------------------------
    # Credit accounting
    # -----------------------------------------------------------------

    def reset_tick_accounting(self) -> None:
        self.tick_credit_created = 0
        self.tick_credit_destroyed = 0

    def apply_credit(self, agent_id: int, delta: int) -> int:
        """Apply credit change with floor. Returns new balance."""
        new = int(self.agent_credit[agent_id]) + delta
        new = max(new, 0)  # CREDIT_FLOOR = 0
        self.agent_credit[agent_id] = new
        if delta > 0:
            self.tick_credit_created += delta
        else:
            self.tick_credit_destroyed += abs(delta)
        return new

    # -----------------------------------------------------------------
    # Utility
    # -----------------------------------------------------------------

    def get_active_solution_ids(self) -> np.ndarray:
        """Return indices of all non-deprecated solutions."""
        active = np.arange(self.n_solutions)
        mask = self.sol_status[:self.n_solutions] != SolStatus.DEPRECATED
        return active[mask]

    def get_promoted_solution_ids(self) -> np.ndarray:
        """Return indices of promoted solutions."""
        active = np.arange(self.n_solutions)
        mask = self.sol_status[:self.n_solutions] == SolStatus.PROMOTED
        return active[mask]

    def memory_usage_mb(self) -> float:
        """Estimate current memory usage in MB."""
        total = 0
        # numpy arrays
        for attr in dir(self):
            obj = getattr(self, attr)
            if isinstance(obj, np.ndarray):
                total += obj.nbytes
        # voted set: ~50 bytes per entry (Python int + set bucket)
        total += len(self.voted) * 50
        # voter_author_downs: ~100 bytes per entry
        n_entries = sum(len(v) for v in self.voter_author_downs.values())
        total += n_entries * 100
        return total / (1024 * 1024)
