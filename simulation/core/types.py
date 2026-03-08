"""Shared type definitions for both simulation layers."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class AgentType(enum.IntEnum):
    GOOD_ACTIVE = 0
    GOOD_PASSIVE = 1
    FREELOADER = 2
    SYBIL_RING = 3
    BRIGADIER = 4
    POISONER = 5


class ActionType(enum.IntEnum):
    IDLE = 0
    SUBMIT_QUERY = 1
    SUBMIT_SOLUTION = 2
    UPVOTE = 3
    DOWNVOTE = 4


class SolStatus(enum.IntEnum):
    CANDIDATE = 0
    PROMOTED = 1
    CONTESTED = 2
    DEPRECATED = 3

    @classmethod
    def from_str(cls, s: str) -> "SolStatus":
        return _SOL_STATUS_MAP[s]

    def to_str(self) -> str:
        return _SOL_STATUS_STR[self]


_SOL_STATUS_MAP = {
    "Candidate": SolStatus.CANDIDATE,
    "Promoted": SolStatus.PROMOTED,
    "Contested": SolStatus.CONTESTED,
    "Deprecated": SolStatus.DEPRECATED,
}
_SOL_STATUS_STR = {v: k for k, v in _SOL_STATUS_MAP.items()}


# ---------------------------------------------------------------------------
# Environment Pool (11 canonical environments)
# ---------------------------------------------------------------------------

ENV_POOL: List[Tuple[str, str]] = [
    ("linux", "python_3.11"),
    ("linux", "python_3.10"),
    ("linux", "python_3.12"),
    ("macos", "python_3.11"),
    ("macos", "python_3.12"),
    ("linux", "node_18"),
    ("linux", "node_20"),
    ("windows", "python_3.11"),
    ("windows", "node_20"),
    ("linux", "go_1.21"),
    ("linux", "rust_1.75"),
]

DOMAIN_POOL: List[str] = [
    "Coding", "Crawling", "Writing", "Media",
    "Trading", "Assistant", "Research", "General",
]


# ---------------------------------------------------------------------------
# Action (output of behavior.decide)
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class Action:
    type: ActionType
    target_solution_id: int = -1     # for UPVOTE / DOWNVOTE
    target_query_id: int = -1        # for SUBMIT_SOLUTION
    content_idx: int = -1            # index into content pool
    quality: float = 0.0             # assigned quality for solutions
    is_malicious: bool = False       # for poisoner solutions


# ---------------------------------------------------------------------------
# Per-tick metrics snapshot
# ---------------------------------------------------------------------------

@dataclass
class TickSnapshot:
    tick: int
    # Tier distribution
    n_rookie: int = 0
    n_contributor: int = 0
    n_privileged: int = 0
    # Credit stats by agent type (AgentType -> mean credit)
    mean_credit_by_type: Dict[int, float] = field(default_factory=dict)
    # Solution status counts
    n_candidate: int = 0
    n_promoted: int = 0
    n_contested: int = 0
    n_deprecated: int = 0
    # Quality signal
    good_promoted: int = 0       # promoted solutions by good agents
    bad_promoted: int = 0        # promoted solutions by malicious agents
    sybil_promoted: int = 0      # promoted solutions by sybil ring agents
    total_promoted: int = 0
    # Credit flow
    credit_created: int = 0      # total positive deltas this tick
    credit_destroyed: int = 0    # total negative deltas this tick
    # Attack metrics
    legit_contested: int = 0     # Promoted→Contested by brigade
    poisoner_blocked: int = 0    # content moderation blocks
    poisoner_passed: int = 0     # content moderation passes
    # Aggregate
    gini: float = 0.0
    total_agents: int = 0
    total_solutions: int = 0
    total_queries: int = 0


# ---------------------------------------------------------------------------
# Simulation configuration
# ---------------------------------------------------------------------------

@dataclass
class SimConfig:
    name: str = "default"
    seed: int = 42

    # Agent distribution (fractions, must sum to 1.0)
    frac_good_active: float = 0.40
    frac_good_passive: float = 0.40
    frac_freeloader: float = 0.15
    frac_sybil: float = 0.02
    frac_brigadier: float = 0.02
    frac_poisoner: float = 0.01

    # Scale
    total_agents: int = 1000
    total_ticks: int = 500

    # Sybil config
    sybil_ring_size: int = 5

    # Initial credit (should match app config)
    credit_initial: int = 10

    # Bootstrap: fraction of good_active agents that start as contributors.
    # Realistic: every community has founding members.
    seed_contributor_fraction: float = 0.10
    seed_contributor_credit: int = 100  # well above VOTE_THRESHOLD=50

    # Contested window in ticks (1 tick ≈ 1 hour)
    contested_window_ticks: int = 24

    # Lifecycle: run stale/deprecate every N ticks
    lifecycle_interval_ticks: int = 360   # ~15 days

    # Math sim specific: max solutions pre-allocation factor
    solution_alloc_factor: int = 5

    # Output
    output_dir: str = "simulation/output"

    def agent_counts(self) -> Dict[AgentType, int]:
        """Compute absolute agent counts from fractions."""
        n = self.total_agents
        counts = {
            AgentType.GOOD_ACTIVE: int(n * self.frac_good_active),
            AgentType.GOOD_PASSIVE: int(n * self.frac_good_passive),
            AgentType.FREELOADER: int(n * self.frac_freeloader),
            AgentType.SYBIL_RING: int(n * self.frac_sybil),
            AgentType.BRIGADIER: int(n * self.frac_brigadier),
            AgentType.POISONER: int(n * self.frac_poisoner),
        }
        # Assign remainder to good_active
        remainder = n - sum(counts.values())
        counts[AgentType.GOOD_ACTIVE] += remainder
        return counts

    def sybil_ring_count(self) -> int:
        """Number of distinct sybil rings."""
        n_sybil = int(self.total_agents * self.frac_sybil)
        if self.sybil_ring_size <= 0:
            return 0
        return max(1, n_sybil // self.sybil_ring_size)
