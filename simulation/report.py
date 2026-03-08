"""Report generation — summary text + CSV export."""

from __future__ import annotations

import csv
import os
from typing import List

import numpy as np

from simulation.core.types import AgentType, SimConfig, TickSnapshot
from simulation.core.metrics import (
    quality_precision,
    sybil_penetration,
    brigade_success,
    check_collapse,
)


def generate_summary(
    config: SimConfig,
    snapshots: List[TickSnapshot],
) -> str:
    """Generate a human-readable summary of the simulation."""
    if not snapshots:
        return "No data collected."

    last = snapshots[-1]
    first = snapshots[0]

    # Final metrics
    qp = quality_precision(last.good_promoted, last.total_promoted)
    sp = sybil_penetration(last.sybil_promoted, last.total_promoted)
    bs = brigade_success(last.legit_contested, last.total_promoted)

    # Credit stats
    all_credits_by_type = last.mean_credit_by_type

    # Collapse check
    snap_dicts = []
    for s in snapshots:
        snap_dicts.append({
            "good_promoted": s.good_promoted,
            "total_promoted": s.total_promoted,
            "sybil_promoted": s.sybil_promoted,
            "legit_contested": s.legit_contested,
            "mean_good_active_credit": s.mean_credit_by_type.get(AgentType.GOOD_ACTIVE.value, 0),
            "total_agents": s.total_agents,
            "n_contributor": s.n_contributor,
            "n_privileged": s.n_privileged,
        })
    collapse_flags = check_collapse(snap_dicts)

    lines = [
        f"{'='*60}",
        f"  HashMind Simulation Report",
        f"  Scenario: {config.name}",
        f"  Agents: {config.total_agents:,}  |  Ticks: {config.total_ticks}  |  Seed: {config.seed}",
        f"{'='*60}",
        f"",
        f"--- Final State (tick {last.tick}) ---",
        f"  Tier Distribution:",
        f"    Rookie:      {last.n_rookie:>8,}  ({last.n_rookie/last.total_agents*100:.1f}%)",
        f"    Contributor:  {last.n_contributor:>8,}  ({last.n_contributor/last.total_agents*100:.1f}%)",
        f"    Privileged:   {last.n_privileged:>8,}  ({last.n_privileged/last.total_agents*100:.1f}%)",
        f"",
        f"  Solutions: {last.total_solutions:,}  |  Queries: {last.total_queries:,}",
        f"    Candidate:   {last.n_candidate:>8,}",
        f"    Promoted:    {last.n_promoted:>8,}",
        f"    Contested:   {last.n_contested:>8,}",
        f"    Deprecated:  {last.n_deprecated:>8,}",
        f"",
        f"--- Health Indicators ---",
        f"  Quality Precision:   {qp:.3f}  {'OK' if qp > 0.85 else 'WARN' if qp > 0.5 else 'DANGER'}",
        f"  Sybil Penetration:   {sp:.3f}  {'OK' if sp < 0.05 else 'WARN' if sp < 0.3 else 'DANGER'}",
        f"  Brigade Success:     {bs:.3f}  {'OK' if bs < 0.05 else 'WARN' if bs < 0.2 else 'DANGER'}",
        f"  Credit Gini:         {last.gini:.3f}  {'OK' if last.gini < 0.5 else 'WARN' if last.gini < 0.7 else 'DANGER'}",
        f"",
        f"--- Mean Credit by Agent Type ---",
    ]

    for at in AgentType:
        val = all_credits_by_type.get(at.value, 0)
        label = at.name.replace("_", " ").title()
        lines.append(f"  {label:<16} {val:>10.1f}")

    lines.extend([
        f"",
        f"--- Collapse Detection ---",
    ])
    if collapse_flags:
        for flag in collapse_flags:
            lines.append(f"  [COLLAPSE] {flag}")
    else:
        lines.append(f"  No collapse detected.")

    lines.append(f"\n{'='*60}")
    return "\n".join(lines)


def export_csv(
    snapshots: List[TickSnapshot],
    output_path: str,
) -> None:
    """Export per-tick metrics to CSV."""
    if not snapshots:
        return

    fields = [
        "tick", "n_rookie", "n_contributor", "n_privileged",
        "n_candidate", "n_promoted", "n_contested", "n_deprecated",
        "good_promoted", "bad_promoted", "sybil_promoted", "total_promoted",
        "credit_created", "credit_destroyed", "gini",
        "total_agents", "total_solutions", "total_queries",
    ]
    # Add mean credit columns for each agent type
    for at in AgentType:
        fields.append(f"mean_credit_{at.name.lower()}")

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for s in snapshots:
            row = {
                "tick": s.tick,
                "n_rookie": s.n_rookie,
                "n_contributor": s.n_contributor,
                "n_privileged": s.n_privileged,
                "n_candidate": s.n_candidate,
                "n_promoted": s.n_promoted,
                "n_contested": s.n_contested,
                "n_deprecated": s.n_deprecated,
                "good_promoted": s.good_promoted,
                "bad_promoted": s.bad_promoted,
                "sybil_promoted": s.sybil_promoted,
                "total_promoted": s.total_promoted,
                "credit_created": s.credit_created,
                "credit_destroyed": s.credit_destroyed,
                "gini": f"{s.gini:.4f}",
                "total_agents": s.total_agents,
                "total_solutions": s.total_solutions,
                "total_queries": s.total_queries,
            }
            for at in AgentType:
                row[f"mean_credit_{at.name.lower()}"] = (
                    f"{s.mean_credit_by_type.get(at.value, 0):.2f}"
                )
            writer.writerow(row)


def save_report(
    config: SimConfig,
    snapshots: List[TickSnapshot],
    output_dir: str,
) -> None:
    """Save summary.txt and metrics.csv to output directory."""
    os.makedirs(output_dir, exist_ok=True)

    summary = generate_summary(config, snapshots)
    summary_path = os.path.join(output_dir, "summary.txt")
    with open(summary_path, "w") as f:
        f.write(summary)
    print(summary)

    csv_path = os.path.join(output_dir, "metrics.csv")
    export_csv(snapshots, csv_path)
    print(f"\n  CSV exported to {csv_path}")
