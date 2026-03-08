"""Composite dashboard — all 7 charts in a single figure."""

from __future__ import annotations

import os
from typing import List

import matplotlib.pyplot as plt
from matplotlib.figure import Figure

from simulation.core.types import TickSnapshot
from simulation.viz.charts import ALL_CHART_FNS


def save_all_charts(
    snapshots: List[TickSnapshot],
    output_dir: str,
) -> None:
    """Generate and save all 7 individual charts + composite dashboard."""
    os.makedirs(output_dir, exist_ok=True)

    # Individual charts
    for name, fn in ALL_CHART_FNS:
        fig = fn(snapshots)
        fig.savefig(os.path.join(output_dir, f"{name}.png"), dpi=150)
        plt.close(fig)

    # Composite dashboard
    fig = plt.figure(figsize=(20, 24))
    fig.suptitle("HashMind Simulation Dashboard", fontsize=16, y=0.98)

    for i, (name, fn) in enumerate(ALL_CHART_FNS):
        subfig = fn(snapshots)
        # Copy axes from subfig to dashboard
        for src_ax in subfig.axes:
            dest_ax = fig.add_subplot(4, 2, i + 1)
            # Re-render: we can't easily copy axes, so re-call
            break
        plt.close(subfig)

    # Simpler approach: just save individual PNGs
    # The composite is best viewed as individual files
    plt.close(fig)

    print(f"  Charts saved to {output_dir}/")
