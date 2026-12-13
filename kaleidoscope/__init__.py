"""Kaleidoscope Protocol: symmetry as compression and error detection."""

from .core import (  # noqa: F401
    POLICIES, SCENARIOS, Pattern, RepairReport, Shard, SymmetryReport, Wedge,
    check_symmetry, corrupt_pattern, decode, drift_pattern, encode,
    encode_wedge, expand, generate_pattern, generate_wedge, orbit_positions,
    pattern_to_bytes, repair, run_benchmark, shannon_entropy, wedge_col_for,
)

__all__ = [
    "POLICIES", "SCENARIOS", "Pattern", "RepairReport", "Shard",
    "SymmetryReport", "Wedge", "check_symmetry", "corrupt_pattern", "decode",
    "drift_pattern", "encode", "encode_wedge", "expand", "generate_pattern",
    "generate_wedge", "orbit_positions", "pattern_to_bytes", "repair",
    "run_benchmark", "shannon_entropy", "wedge_col_for",
]
