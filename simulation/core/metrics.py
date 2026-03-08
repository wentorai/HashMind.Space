"""Health indicator formulas — shared by both layers.

All functions are pure: they take numeric arrays/scalars and return floats.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np


def gini_coefficient(credits: np.ndarray) -> float:
    """Compute Gini coefficient of credit distribution.

    Returns 0.0 (perfect equality) to 1.0 (one agent has everything).
    """
    if len(credits) == 0:
        return 0.0
    sorted_c = np.sort(credits).astype(np.float64)
    n = len(sorted_c)
    total = sorted_c.sum()
    if total == 0:
        return 0.0
    index = np.arange(1, n + 1, dtype=np.float64)
    return float((2.0 * (index * sorted_c).sum() / (n * total)) - (n + 1) / n)


def quality_precision(good_promoted: int, total_promoted: int) -> float:
    """Fraction of promoted solutions that are from good agents."""
    if total_promoted == 0:
        return 1.0
    return good_promoted / total_promoted


def sybil_penetration(sybil_promoted: int, total_promoted: int) -> float:
    """Fraction of promoted solutions authored by sybil ring agents."""
    if total_promoted == 0:
        return 0.0
    return sybil_promoted / total_promoted


def brigade_success(legit_contested: int, total_promoted: int) -> float:
    """Fraction of legitimately-promoted solutions forced to Contested by brigade."""
    if total_promoted == 0:
        return 0.0
    return legit_contested / total_promoted


def good_agent_velocity(
    mean_credit_prev: float,
    mean_credit_curr: float,
) -> float:
    """Change in mean good_active credit per tick. Positive = healthy."""
    return mean_credit_curr - mean_credit_prev


# ---------------------------------------------------------------------------
# Collapse detection
# ---------------------------------------------------------------------------

COLLAPSE_WINDOW = 50  # consecutive ticks

# Thresholds
QUALITY_PRECISION_DANGER = 0.50
SYBIL_PENETRATION_DANGER = 0.30
BRIGADE_SUCCESS_DANGER = 0.20
CONTRIBUTOR_FRACTION_MIN = 0.10


def check_collapse(snapshots: List[Dict]) -> List[str]:
    """Check last COLLAPSE_WINDOW snapshots for collapse indicators.

    Returns list of triggered indicator names (empty = healthy).
    """
    if len(snapshots) < COLLAPSE_WINDOW:
        return []

    recent = snapshots[-COLLAPSE_WINDOW:]
    flags: List[str] = []

    # 1. Quality precision sustained below threshold
    qp_values = [
        quality_precision(s.get("good_promoted", 0), s.get("total_promoted", 0))
        for s in recent
    ]
    if all(v < QUALITY_PRECISION_DANGER for v in qp_values):
        flags.append("quality_precision_collapse")

    # 2. Sybil penetration sustained above threshold
    sp_values = [
        sybil_penetration(s.get("sybil_promoted", 0), s.get("total_promoted", 0))
        for s in recent
    ]
    if all(v > SYBIL_PENETRATION_DANGER for v in sp_values):
        flags.append("sybil_penetration_collapse")

    # 3. Good agent velocity sustained negative
    velocities = []
    for i in range(1, len(recent)):
        prev_credit = recent[i - 1].get("mean_good_active_credit", 0)
        curr_credit = recent[i].get("mean_good_active_credit", 0)
        velocities.append(curr_credit - prev_credit)
    if velocities and all(v < 0 for v in velocities):
        flags.append("good_velocity_collapse")

    # 4. Contributor + Privileged fraction below minimum
    frac_values = []
    for s in recent:
        total = s.get("total_agents", 1)
        non_rookie = s.get("n_contributor", 0) + s.get("n_privileged", 0)
        frac_values.append(non_rookie / max(total, 1))
    if all(v < CONTRIBUTOR_FRACTION_MIN for v in frac_values):
        flags.append("tier_stagnation_collapse")

    return flags
