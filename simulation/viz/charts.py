"""7 chart types for simulation output — shared by both layers."""

from __future__ import annotations

from typing import List

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.figure import Figure

from simulation.core.types import AgentType, TickSnapshot

# Consistent colors
AGENT_COLORS = {
    AgentType.GOOD_ACTIVE.value: "#2ecc71",
    AgentType.GOOD_PASSIVE.value: "#3498db",
    AgentType.FREELOADER.value: "#95a5a6",
    AgentType.SYBIL_RING.value: "#e74c3c",
    AgentType.BRIGADIER.value: "#e67e22",
    AgentType.POISONER.value: "#9b59b6",
}
AGENT_LABELS = {
    AgentType.GOOD_ACTIVE.value: "Good Active",
    AgentType.GOOD_PASSIVE.value: "Good Passive",
    AgentType.FREELOADER.value: "Freeloader",
    AgentType.SYBIL_RING.value: "Sybil Ring",
    AgentType.BRIGADIER.value: "Brigadier",
    AgentType.POISONER.value: "Poisoner",
}

TIER_COLORS = {"Rookie": "#e74c3c", "Contributor": "#f39c12", "Privileged": "#2ecc71"}


def _ticks(snapshots: List[TickSnapshot]) -> np.ndarray:
    return np.array([s.tick for s in snapshots])


# -----------------------------------------------------------------------
# 1. Tier Distribution — stacked area
# -----------------------------------------------------------------------

def chart_tier_distribution(snapshots: List[TickSnapshot]) -> Figure:
    fig, ax = plt.subplots(figsize=(10, 5))
    t = _ticks(snapshots)
    rookie = np.array([s.n_rookie for s in snapshots])
    contrib = np.array([s.n_contributor for s in snapshots])
    priv = np.array([s.n_privileged for s in snapshots])

    ax.stackplot(
        t, rookie, contrib, priv,
        labels=["Rookie", "Contributor", "Privileged"],
        colors=[TIER_COLORS["Rookie"], TIER_COLORS["Contributor"], TIER_COLORS["Privileged"]],
        alpha=0.8,
    )
    ax.set_xlabel("Tick")
    ax.set_ylabel("Agent Count")
    ax.set_title("Tier Distribution Over Time")
    ax.legend(loc="upper left")
    fig.tight_layout()
    return fig


# -----------------------------------------------------------------------
# 2. Credit Gini — line with threshold markers
# -----------------------------------------------------------------------

def chart_credit_gini(snapshots: List[TickSnapshot]) -> Figure:
    fig, ax = plt.subplots(figsize=(10, 4))
    t = _ticks(snapshots)
    gini = np.array([s.gini for s in snapshots])

    ax.plot(t, gini, color="#2c3e50", linewidth=1.5, label="Gini")
    ax.axhline(y=0.3, color="#2ecc71", linestyle="--", alpha=0.7, label="Healthy (<0.3)")
    ax.axhline(y=0.7, color="#e74c3c", linestyle="--", alpha=0.7, label="Danger (>0.7)")
    ax.set_xlabel("Tick")
    ax.set_ylabel("Gini Coefficient")
    ax.set_title("Credit Inequality (Gini)")
    ax.set_ylim(0, 1)
    ax.legend()
    fig.tight_layout()
    return fig


# -----------------------------------------------------------------------
# 3. Average Credit by Type — 6 lines
# -----------------------------------------------------------------------

def chart_credit_by_type(snapshots: List[TickSnapshot]) -> Figure:
    fig, ax = plt.subplots(figsize=(10, 5))
    t = _ticks(snapshots)

    for at in AgentType:
        values = np.array([
            s.mean_credit_by_type.get(at.value, 0) for s in snapshots
        ])
        ax.plot(
            t, values,
            color=AGENT_COLORS[at.value],
            label=AGENT_LABELS[at.value],
            linewidth=1.5,
        )

    ax.set_xlabel("Tick")
    ax.set_ylabel("Mean Credit")
    ax.set_title("Average Credit by Agent Type")
    ax.legend(loc="upper left")
    fig.tight_layout()
    return fig


# -----------------------------------------------------------------------
# 4. Content Quality Signal — dual axis
# -----------------------------------------------------------------------

def chart_quality_signal(snapshots: List[TickSnapshot]) -> Figure:
    fig, ax1 = plt.subplots(figsize=(10, 4))
    t = _ticks(snapshots)

    # Quality precision
    qp = np.array([
        s.good_promoted / s.total_promoted if s.total_promoted > 0 else 1.0
        for s in snapshots
    ])
    ax1.plot(t, qp, color="#2ecc71", linewidth=1.5, label="Quality Precision")
    ax1.set_xlabel("Tick")
    ax1.set_ylabel("Quality Precision", color="#2ecc71")
    ax1.set_ylim(0, 1.1)

    # Sybil penetration
    ax2 = ax1.twinx()
    sp = np.array([
        s.sybil_promoted / s.total_promoted if s.total_promoted > 0 else 0.0
        for s in snapshots
    ])
    ax2.plot(t, sp, color="#e74c3c", linewidth=1.5, label="Sybil Penetration")
    ax2.set_ylabel("Sybil Penetration", color="#e74c3c")
    ax2.set_ylim(0, 1.1)

    ax1.set_title("Content Quality Signal")
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper right")
    fig.tight_layout()
    return fig


# -----------------------------------------------------------------------
# 5. Solution Status — stacked bar (sampled)
# -----------------------------------------------------------------------

def chart_solution_status(snapshots: List[TickSnapshot]) -> Figure:
    fig, ax = plt.subplots(figsize=(10, 4))

    # Sample every N ticks for readability
    n = len(snapshots)
    step = max(1, n // 40)
    sampled = snapshots[::step]
    t = np.array([s.tick for s in sampled])
    width = max(1, step * 0.8)

    cand = np.array([s.n_candidate for s in sampled])
    prom = np.array([s.n_promoted for s in sampled])
    cont = np.array([s.n_contested for s in sampled])
    depr = np.array([s.n_deprecated for s in sampled])

    ax.bar(t, cand, width=width, label="Candidate", color="#3498db", alpha=0.8)
    ax.bar(t, prom, width=width, bottom=cand, label="Promoted", color="#2ecc71", alpha=0.8)
    ax.bar(t, cont, width=width, bottom=cand + prom, label="Contested", color="#e67e22", alpha=0.8)
    ax.bar(t, depr, width=width, bottom=cand + prom + cont, label="Deprecated", color="#95a5a6", alpha=0.8)

    ax.set_xlabel("Tick")
    ax.set_ylabel("Solution Count")
    ax.set_title("Solution Status Distribution")
    ax.legend(loc="upper left")
    fig.tight_layout()
    return fig


# -----------------------------------------------------------------------
# 6. Attack Effectiveness — 3 subplots
# -----------------------------------------------------------------------

def chart_attack_effectiveness(snapshots: List[TickSnapshot]) -> Figure:
    fig, axes = plt.subplots(1, 3, figsize=(14, 4))
    t = _ticks(snapshots)

    # Sybil success rate
    sybil_rate = np.array([
        s.sybil_promoted / s.total_promoted if s.total_promoted > 0 else 0.0
        for s in snapshots
    ])
    axes[0].plot(t, sybil_rate, color="#e74c3c", linewidth=1.2)
    axes[0].axhline(y=0.05, color="#2ecc71", linestyle="--", alpha=0.5)
    axes[0].set_title("Sybil Success Rate")
    axes[0].set_ylim(0, max(0.5, sybil_rate.max() * 1.2) if len(sybil_rate) > 0 else 0.5)

    # Brigade success (legit_contested / total_promoted)
    brigade_rate = np.array([
        s.legit_contested / s.total_promoted if s.total_promoted > 0 else 0.0
        for s in snapshots
    ])
    axes[1].plot(t, brigade_rate, color="#e67e22", linewidth=1.2)
    axes[1].axhline(y=0.05, color="#2ecc71", linestyle="--", alpha=0.5)
    axes[1].set_title("Brigade Success Rate")
    axes[1].set_ylim(0, max(0.5, brigade_rate.max() * 1.2) if len(brigade_rate) > 0 else 0.5)

    # Poisoner block rate
    blocked = np.array([s.poisoner_blocked for s in snapshots], dtype=np.float64)
    passed = np.array([s.poisoner_passed for s in snapshots], dtype=np.float64)
    total_poison = blocked + passed
    block_rate = np.divide(blocked, total_poison, out=np.zeros_like(blocked), where=total_poison > 0)
    axes[2].plot(t, block_rate, color="#9b59b6", linewidth=1.2)
    axes[2].set_title("Poisoner Block Rate")
    axes[2].set_ylim(0, 1.1)

    for ax in axes:
        ax.set_xlabel("Tick")
    fig.suptitle("Attack Effectiveness", fontsize=13)
    fig.tight_layout()
    return fig


# -----------------------------------------------------------------------
# 7. Credit Flow — cumulative bar
# -----------------------------------------------------------------------

def chart_credit_flow(snapshots: List[TickSnapshot]) -> Figure:
    fig, ax = plt.subplots(figsize=(10, 4))
    t = _ticks(snapshots)

    created = np.array([s.credit_created for s in snapshots])
    destroyed = np.array([s.credit_destroyed for s in snapshots])

    # Cumulative
    cum_created = np.cumsum(created)
    cum_destroyed = np.cumsum(destroyed)

    ax.fill_between(t, cum_created, alpha=0.6, color="#2ecc71", label="Created")
    ax.fill_between(t, -cum_destroyed, alpha=0.6, color="#e74c3c", label="Destroyed")
    ax.axhline(y=0, color="#2c3e50", linewidth=0.5)

    ax.set_xlabel("Tick")
    ax.set_ylabel("Cumulative Credit")
    ax.set_title("Credit Flow (Created vs Destroyed)")
    ax.legend()
    fig.tight_layout()
    return fig


# -----------------------------------------------------------------------
# All charts list
# -----------------------------------------------------------------------

ALL_CHART_FNS = [
    ("tier_distribution", chart_tier_distribution),
    ("credit_gini", chart_credit_gini),
    ("credit_by_type", chart_credit_by_type),
    ("quality_signal", chart_quality_signal),
    ("solution_status", chart_solution_status),
    ("attack_effectiveness", chart_attack_effectiveness),
    ("credit_flow", chart_credit_flow),
]
