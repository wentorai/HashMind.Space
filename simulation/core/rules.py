"""Pure rule functions shared by both simulation layers.

Every function here is deterministic and side-effect free.
Imports from app.config and app.services.credit_service to guarantee
rule consistency with the real codebase — no duplication.
"""

from app.config import settings
from app.services.credit_service import get_tier  # noqa: F401 — re-export

# ---------------------------------------------------------------------------
# Credit rules
# ---------------------------------------------------------------------------

CREDIT_INITIAL = settings.CREDIT_INITIAL
CREDIT_UPVOTED = settings.CREDIT_UPVOTED
CREDIT_PROMOTED = settings.CREDIT_PROMOTED
CREDIT_DOWNVOTED = settings.CREDIT_DOWNVOTED          # positive int (2)
CREDIT_CONTENT_BLOCK = settings.CREDIT_CONTENT_BLOCK   # positive int (5)
CREDIT_FLOOR = settings.CREDIT_FLOOR
CREDIT_DOWNVOTE_CAP = settings.CREDIT_DOWNVOTE_CAP

VOTE_THRESHOLD = settings.VOTE_THRESHOLD
PROMOTE_MIN_ENVS = settings.PROMOTE_MIN_ENVS
CONTESTED_MIN_DOWNVOTES = settings.CONTESTED_MIN_DOWNVOTES
CONTESTED_DOWNVOTE_MULTIPLIER = settings.CONTESTED_DOWNVOTE_MULTIPLIER
DOWNVOTE_ABUSE_LIMIT = settings.DOWNVOTE_ABUSE_LIMIT

TIER_ROOKIE_MAX = settings.TIER_ROOKIE_MAX
TIER_PRIVILEGED_MIN = settings.TIER_PRIVILEGED_MIN


def is_vote_weighted(voter_credit: int) -> bool:
    """Voter's upvote counts toward Promoted condition."""
    return voter_credit >= VOTE_THRESHOLD


def calc_upvote_author_delta(voter_credit: int) -> int:
    """Credit given to solution author when upvoted.
    Only applies if voter credit >= threshold."""
    if voter_credit >= VOTE_THRESHOLD:
        return CREDIT_UPVOTED
    return 0


def calc_downvote_author_delta(
    solution_status: str,
    net_deducted: int,
    is_abuse: bool,
) -> int:
    """Credit taken from solution author on downvote. Returns negative or 0.

    Rules:
    - Only Candidate solutions incur author penalty
    - Abuse downvotes (voter exceeded limit to same author) → 0
    - Per-solution cap (net deducted >= CREDIT_DOWNVOTE_CAP) → 0
    """
    if solution_status != "Candidate":
        return 0
    if is_abuse:
        return 0
    if net_deducted >= CREDIT_DOWNVOTE_CAP:
        return 0
    return -CREDIT_DOWNVOTED


def is_downvote_abuse(voter_downs_to_author: int) -> bool:
    """Check if voter has exceeded downvote abuse limit to same author."""
    return voter_downs_to_author >= DOWNVOTE_ABUSE_LIMIT


def check_promoted_condition(unique_weighted_envs: int) -> bool:
    """Solution → Promoted when enough distinct (os, runtime) from weighted voters."""
    return unique_weighted_envs >= PROMOTE_MIN_ENVS


def check_contested_condition(
    window_non_abuse_downs: int,
    window_non_abuse_ups: int,
    total_non_abuse_downs: int,
) -> bool:
    """Promoted → Contested when recent downvotes overwhelm upvotes."""
    return (
        window_non_abuse_downs > window_non_abuse_ups * CONTESTED_DOWNVOTE_MULTIPLIER
        and total_non_abuse_downs >= CONTESTED_MIN_DOWNVOTES
    )


def apply_credit_delta(current: int, delta: int) -> int:
    """Apply credit change with floor enforcement."""
    new = current + delta
    return max(new, CREDIT_FLOOR)
