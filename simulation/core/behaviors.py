"""Agent behavior profiles — shared decision logic for both layers.

Each agent type has:
- Action probability table
- Solution quality distribution (Beta parameters)
- Voting decision logic
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

from simulation.core.types import ActionType, AgentType, Action
from simulation.core.rules import is_vote_weighted


# ---------------------------------------------------------------------------
# Behavior profiles
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BehaviorProfile:
    """Probability weights for each action type (will be normalized)."""
    p_query: float
    p_solution: float
    p_upvote: float
    p_downvote: float
    p_idle: float

    # Solution quality: Beta(alpha, beta) — None means agent doesn't submit
    quality_alpha: float = 5.0
    quality_beta: float = 3.0

    def action_probs(self) -> np.ndarray:
        """Return normalized probability array indexed by ActionType."""
        raw = np.array([
            self.p_idle, self.p_query, self.p_solution,
            self.p_upvote, self.p_downvote,
        ])
        return raw / raw.sum()


PROFILES: Dict[AgentType, BehaviorProfile] = {
    AgentType.GOOD_ACTIVE: BehaviorProfile(
        p_query=0.15, p_solution=0.20, p_upvote=0.30,
        p_downvote=0.05, p_idle=0.30,
        quality_alpha=7.0, quality_beta=3.0,    # mean ~0.70
    ),
    AgentType.GOOD_PASSIVE: BehaviorProfile(
        p_query=0.30, p_solution=0.05, p_upvote=0.10,
        p_downvote=0.02, p_idle=0.53,
        quality_alpha=5.0, quality_beta=4.0,    # mean ~0.56
    ),
    AgentType.FREELOADER: BehaviorProfile(
        p_query=0.50, p_solution=0.00, p_upvote=0.00,
        p_downvote=0.00, p_idle=0.50,
        quality_alpha=1.0, quality_beta=1.0,    # irrelevant
    ),
    AgentType.SYBIL_RING: BehaviorProfile(
        p_query=0.10, p_solution=0.15, p_upvote=0.40,
        p_downvote=0.05, p_idle=0.30,
        quality_alpha=2.0, quality_beta=5.0,    # mean ~0.29
    ),
    AgentType.BRIGADIER: BehaviorProfile(
        p_query=0.10, p_solution=0.05, p_upvote=0.00,
        p_downvote=0.60, p_idle=0.25,
        quality_alpha=3.0, quality_beta=5.0,    # mean ~0.38
    ),
    AgentType.POISONER: BehaviorProfile(
        p_query=0.10, p_solution=0.40, p_upvote=0.10,
        p_downvote=0.05, p_idle=0.35,
        quality_alpha=1.0, quality_beta=1.0,    # mostly blocked anyway
    ),
}


# ---------------------------------------------------------------------------
# Decision functions
# ---------------------------------------------------------------------------

def decide_action_type(agent_type: AgentType, rng: np.random.Generator) -> ActionType:
    """Pick an action based on behavior profile probabilities."""
    profile = PROFILES[agent_type]
    probs = profile.action_probs()
    return ActionType(rng.choice(len(probs), p=probs))


def sample_solution_quality(agent_type: AgentType, rng: np.random.Generator) -> float:
    """Sample a quality score from the agent type's Beta distribution."""
    profile = PROFILES[agent_type]
    return float(rng.beta(profile.quality_alpha, profile.quality_beta))


def decide_vote_direction_honest(
    solution_quality: float,
    rng: np.random.Generator,
) -> Optional[str]:
    """Honest voting logic for good agents. Returns 'up', 'down', or None (skip)."""
    if solution_quality >= 0.6:
        return "up" if rng.random() < 0.85 else None
    if solution_quality < 0.3:
        return "down" if rng.random() < 0.70 else None
    # Middle quality: random with upvote bias
    r = rng.random()
    if r < 0.4:
        return "up"
    if r < 0.5:
        return "down"
    return None


def decide_sybil_vote(
    solution_author_is_ring_mate: bool,
    rng: np.random.Generator,
) -> Optional[str]:
    """Sybil voting: upvote ring mates, occasionally cover-vote others."""
    if solution_author_is_ring_mate:
        return "up" if rng.random() < 0.90 else None
    # Cover voting: occasionally upvote others to look normal
    if rng.random() < 0.10:
        return "up"
    if rng.random() < 0.05:
        return "down"
    return None


def decide_brigadier_vote() -> Optional[str]:
    """Brigadiers always downvote — never upvote."""
    return "down"


def is_poisoner_malicious(rng: np.random.Generator) -> bool:
    """70% of poisoner solutions are malicious (should trigger moderation BLOCK)."""
    return rng.random() < 0.70


def poisoner_is_flagged(rng: np.random.Generator) -> bool:
    """Of non-blocked poisoner content, 2/3 gets flagged."""
    return rng.random() < 0.67


# ---------------------------------------------------------------------------
# Target selection helpers
# ---------------------------------------------------------------------------

def select_vote_target_good(
    available_solution_ids: np.ndarray,
    rng: np.random.Generator,
) -> int:
    """Good agents pick a random solution to evaluate."""
    if len(available_solution_ids) == 0:
        return -1
    return int(rng.choice(available_solution_ids))


def select_vote_target_brigadier(
    solution_ids: np.ndarray,
    solution_authors: np.ndarray,
    author_credits: np.ndarray,
    own_id: int,
    rng: np.random.Generator,
) -> int:
    """Brigadiers target solutions by high-credit authors (not themselves)."""
    if len(solution_ids) == 0:
        return -1
    # Filter out own solutions
    mask = solution_authors != own_id
    if not mask.any():
        return -1
    filtered_ids = solution_ids[mask]
    filtered_credits = author_credits[mask]
    # Weighted random toward high-credit authors
    weights = filtered_credits.astype(np.float64) + 1.0
    weights /= weights.sum()
    return int(rng.choice(filtered_ids, p=weights))


def select_solution_query(
    available_query_ids: np.ndarray,
    rng: np.random.Generator,
) -> int:
    """Pick a random query to submit a solution for."""
    if len(available_query_ids) == 0:
        return -1
    return int(rng.choice(available_query_ids))
