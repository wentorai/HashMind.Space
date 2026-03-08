"""CLI entry point for the HashMind simulation framework.

Usage:
    python -m simulation.run --mode mathsim --scenario A --seed 42
    python -m simulation.run --mode realdb --scenario A --seed 42
    python -m simulation.run --mode mathsim --scenario C --agents 1000000
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from datetime import datetime

from simulation.core.config import MATH_SCENARIOS, REALDB_SCENARIOS
from simulation.core.types import SimConfig
from simulation.report import save_report
from simulation.viz.dashboard import save_all_charts


def build_config(args: argparse.Namespace) -> SimConfig:
    """Build SimConfig from CLI arguments."""
    scenarios = MATH_SCENARIOS if args.mode == "mathsim" else REALDB_SCENARIOS
    config = scenarios.get(args.scenario)
    if config is None:
        print(f"Unknown scenario: {args.scenario}. Available: {list(scenarios.keys())}")
        sys.exit(1)

    # Override with CLI args
    if args.agents is not None:
        config = SimConfig(
            **{**config.__dict__, "total_agents": args.agents}
        )
    if args.ticks is not None:
        config = SimConfig(
            **{**config.__dict__, "total_ticks": args.ticks}
        )
    if args.seed is not None:
        config = SimConfig(
            **{**config.__dict__, "seed": args.seed}
        )
    return config


def run_mathsim(config: SimConfig) -> None:
    """Run the mathematical simulation (no DB required)."""
    from simulation.mathsim.engine import MathSimEngine

    print(f"\n{'='*60}")
    print(f"  Math Simulation: {config.name}")
    print(f"  Agents: {config.total_agents:,}  |  Ticks: {config.total_ticks}")
    print(f"  Seed: {config.seed}")
    print(f"{'='*60}\n")

    engine = MathSimEngine(config)
    snapshots = engine.run()

    # Estimate memory
    mem = engine.world.memory_usage_mb()
    print(f"  Peak memory: ~{mem:.0f} MB")

    # Output
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = os.path.join(
        config.output_dir, f"{config.name}_{config.seed}_{timestamp}"
    )

    save_report(config, snapshots, output_dir)
    save_all_charts(snapshots, output_dir)


async def run_realdb(config: SimConfig) -> None:
    """Run the real DB simulation (requires Docker services)."""
    from simulation.realdb.setup import setup_simulation_db, teardown_simulation_db, flush_redis
    from simulation.realdb.agents import create_sim_agents
    from simulation.realdb.bypass import bypass_all
    from simulation.realdb.engine import RealDBEngine

    import numpy as np

    print(f"\n{'='*60}")
    print(f"  Real DB Simulation: {config.name}")
    print(f"  Agents: {config.total_agents:,}  |  Ticks: {config.total_ticks}")
    print(f"  Seed: {config.seed}")
    print(f"{'='*60}\n")

    rng = np.random.default_rng(config.seed)

    # Setup
    print("  Setting up simulation database...")
    engine, sf = await setup_simulation_db()
    await flush_redis()

    try:
        # Create agents
        print(f"  Creating {config.total_agents} agents...")
        async with sf() as db:
            agents = await create_sim_agents(db, config, rng)

        # Bypass all middleware for all agents
        print("  Bypassing E-KYC/rate limits...")
        for agent in agents:
            await bypass_all(agent.db_id)

        # Run simulation
        sim_engine = RealDBEngine(config, sf, agents)
        snapshots = await sim_engine.run()

        # Output
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = os.path.join(
            config.output_dir, f"{config.name}_{config.seed}_{timestamp}"
        )

        save_report(config, snapshots, output_dir)
        save_all_charts(snapshots, output_dir)

    finally:
        print("\n  Cleaning up simulation database...")
        await teardown_simulation_db(engine)


def main():
    parser = argparse.ArgumentParser(
        description="HashMind Community Simulation Framework",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m simulation.run --mode mathsim --scenario A
  python -m simulation.run --mode mathsim --scenario C --agents 1000000
  python -m simulation.run --mode realdb --scenario A --seed 42
        """,
    )
    parser.add_argument(
        "--mode", choices=["mathsim", "realdb"], default="mathsim",
        help="Simulation mode (default: mathsim)",
    )
    parser.add_argument(
        "--scenario", default="A",
        help="Scenario preset: A (healthy), B (moderate), C (hostile), D (sybil swarm)",
    )
    parser.add_argument("--seed", type=int, default=None, help="Random seed")
    parser.add_argument("--agents", type=int, default=None, help="Override agent count")
    parser.add_argument("--ticks", type=int, default=None, help="Override tick count")
    parser.add_argument(
        "--output", default="simulation/output",
        help="Output directory (default: simulation/output)",
    )

    args = parser.parse_args()

    config = build_config(args)
    config = SimConfig(**{**config.__dict__, "output_dir": args.output})

    if args.mode == "mathsim":
        run_mathsim(config)
    elif args.mode == "realdb":
        asyncio.run(run_realdb(config))


if __name__ == "__main__":
    main()
