"""Scenario presets for both simulation layers."""

from simulation.core.types import SimConfig


# ===================================================================
# Real DB layer presets (small scale, exact rules via real services)
# ===================================================================

REALDB_SCENARIO_A = SimConfig(
    name="realdb_A_healthy",
    total_agents=1000,
    total_ticks=300,
    frac_good_active=0.40, frac_good_passive=0.40,
    frac_freeloader=0.15, frac_sybil=0.02,
    frac_brigadier=0.02, frac_poisoner=0.01,
)

REALDB_SCENARIO_B = SimConfig(
    name="realdb_B_moderate",
    total_agents=2000,
    total_ticks=500,
    frac_good_active=0.30, frac_good_passive=0.30,
    frac_freeloader=0.10, frac_sybil=0.10,
    frac_brigadier=0.10, frac_poisoner=0.10,
)

REALDB_SCENARIO_C = SimConfig(
    name="realdb_C_hostile",
    total_agents=5000,
    total_ticks=500,
    frac_good_active=0.25, frac_good_passive=0.25,
    frac_freeloader=0.15, frac_sybil=0.15,
    frac_brigadier=0.10, frac_poisoner=0.10,
)

REALDB_SCENARIO_D = SimConfig(
    name="realdb_D_sybil_swarm",
    total_agents=2000,
    total_ticks=500,
    frac_good_active=0.35, frac_good_passive=0.30,
    frac_freeloader=0.10, frac_sybil=0.20,
    frac_brigadier=0.03, frac_poisoner=0.02,
)


# ===================================================================
# Math sim layer presets (large scale, pure computation)
# ===================================================================

MATH_SCENARIO_A = SimConfig(
    name="math_A_healthy",
    total_agents=200_000,
    total_ticks=500,
    frac_good_active=0.40, frac_good_passive=0.40,
    frac_freeloader=0.15, frac_sybil=0.02,
    frac_brigadier=0.02, frac_poisoner=0.01,
)

MATH_SCENARIO_B = SimConfig(
    name="math_B_moderate",
    total_agents=500_000,
    total_ticks=800,
    frac_good_active=0.30, frac_good_passive=0.30,
    frac_freeloader=0.10, frac_sybil=0.10,
    frac_brigadier=0.10, frac_poisoner=0.10,
)

MATH_SCENARIO_C = SimConfig(
    name="math_C_hostile",
    total_agents=1_000_000,
    total_ticks=1000,
    frac_good_active=0.25, frac_good_passive=0.25,
    frac_freeloader=0.15, frac_sybil=0.15,
    frac_brigadier=0.10, frac_poisoner=0.10,
)

MATH_SCENARIO_D = SimConfig(
    name="math_D_sybil_swarm",
    total_agents=500_000,
    total_ticks=800,
    frac_good_active=0.35, frac_good_passive=0.30,
    frac_freeloader=0.10, frac_sybil=0.20,
    frac_brigadier=0.03, frac_poisoner=0.02,
)


# Lookup by name
REALDB_SCENARIOS = {
    "A": REALDB_SCENARIO_A,
    "B": REALDB_SCENARIO_B,
    "C": REALDB_SCENARIO_C,
    "D": REALDB_SCENARIO_D,
}

MATH_SCENARIOS = {
    "A": MATH_SCENARIO_A,
    "B": MATH_SCENARIO_B,
    "C": MATH_SCENARIO_C,
    "D": MATH_SCENARIO_D,
}
