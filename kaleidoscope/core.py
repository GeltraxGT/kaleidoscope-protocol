"""Kaleidoscope Protocol core simulation (stdlib only).

Model
-----
A small *wedge* of shards (a ``rows`` x ``wedge_cols`` grid; each cell packs a
colour and a shape into one byte) is multiplied by mirrors into a full
pattern of ``rows`` x ``wedge_cols * mirrors`` cells.  Sector ``s`` of the
full pattern shows the wedge either as-is (even ``s``) or reflected
left-right (odd ``s``) -- the dihedral action, flattened onto a grid.  Every
wedge cell therefore has exactly ``mirrors`` symmetric copies (its *orbit*)
in the full pattern.

Two consequences are measured, not assumed:

* Compression: a perfectly symmetric pattern can be stored as its wedge
  only and regenerated exactly.  Asymmetric content cannot: :func:`encode`
  refuses it rather than silently losing information.  Mirrors add no
  information, so diversity is capped by wedge entropy.
* Error detection/repair: symmetric copies must agree.  Disagreement within
  an orbit locates corruption to that orbit, and a majority vote across the
  orbit repairs it -- unless corruption wins the majority (or flips every
  copy identically, which is undetectable in principle).  The benchmark
  accounts for detected / repaired / undetected / miscorrected cells
  explicitly against ground truth; nothing is silent.

Corruption model: flips are applied to the *expanded* pattern, identically
for every policy (same seeded positions and values).  ``stored_bytes`` is
the size of each policy's stored representation of the original pattern.
"""

from __future__ import annotations

import math
import struct
import zlib
from collections import Counter
from dataclasses import dataclass
from random import Random

__all__ = [
    "Shard", "Wedge", "Pattern", "SymmetryReport", "RepairReport",
    "SCENARIOS", "POLICIES",
    "generate_wedge", "expand", "generate_pattern",
    "wedge_col_for", "orbit_positions",
    "encode", "encode_wedge", "decode", "pattern_to_bytes",
    "check_symmetry", "repair", "corrupt_pattern", "drift_pattern",
    "shannon_entropy", "run_benchmark",
]

_MAGIC = b"KLP1"
_HEADER = struct.Struct(">4sHHHI")  # magic, rows, wedge_cols, mirrors, crc32


# --------------------------------------------------------------------------
# Data types
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Shard:
    """One shard in the wedge: a position plus colour/shape values."""
    row: int
    col: int
    colour: int
    shape: int

    @property
    def value(self) -> int:
        return (self.colour << 4) | self.shape


def _check_grid(rows: int, cols: int, cells) -> tuple:
    if rows <= 0 or cols <= 0:
        raise ValueError("rows and cols must be positive")
    cells = tuple(cells)
    if len(cells) != rows * cols:
        raise ValueError(f"expected {rows * cols} cells, got {len(cells)}")
    if any(not isinstance(c, int) or not 0 <= c <= 255 for c in cells):
        raise ValueError("cells must be ints in 0..255")
    return cells


@dataclass(frozen=True)
class Wedge:
    """The stored wedge: ``rows`` x ``cols`` cells, row-major."""
    rows: int
    cols: int
    cells: tuple

    def __post_init__(self):
        object.__setattr__(self, "cells", _check_grid(self.rows, self.cols, self.cells))

    def cell(self, row: int, col: int) -> int:
        return self.cells[row * self.cols + col]

    @property
    def shards(self) -> list:
        return [Shard(r, c, self.cell(r, c) >> 4, self.cell(r, c) & 0x0F)
                for r in range(self.rows) for c in range(self.cols)]

    def to_bytes(self) -> bytes:
        return bytes(self.cells)


@dataclass(frozen=True)
class Pattern:
    """The expanded pattern: ``rows`` x ``wedge_cols * mirrors`` cells."""
    rows: int
    wedge_cols: int
    mirrors: int
    cells: tuple

    def __post_init__(self):
        if self.mirrors <= 0:
            raise ValueError("mirrors must be positive")
        object.__setattr__(
            self, "cells",
            _check_grid(self.rows, self.wedge_cols * self.mirrors, self.cells))

    @property
    def cols(self) -> int:
        return self.wedge_cols * self.mirrors

    @property
    def pattern_cells(self) -> int:
        return self.rows * self.cols

    def cell(self, row: int, col: int) -> int:
        return self.cells[row * self.cols + col]

    def with_cells(self, cells) -> "Pattern":
        return Pattern(self.rows, self.wedge_cols, self.mirrors, tuple(cells))


@dataclass(frozen=True)
class SymmetryReport:
    orbits_checked: int
    disagreeing_orbits: int
    residual_cells: int  # cells disagreeing with their orbit majority

    @property
    def is_symmetric(self) -> bool:
        return self.residual_cells == 0


@dataclass(frozen=True)
class RepairReport:
    residual_cells: int      # observable disagreement before repair
    disagreeing_orbits: int
    changed_cells: int       # cells the majority vote overwrote


# --------------------------------------------------------------------------
# Generation and mirror expansion
# --------------------------------------------------------------------------

def generate_wedge(seed, rows: int = 8, cols: int = 6,
                   palette: int = 8, shapes: int = 4) -> Wedge:
    """Deterministically generate a wedge of shards from ``seed``."""
    if not 1 <= palette <= 16 or not 1 <= shapes <= 16:
        raise ValueError("palette and shapes must be in 1..16 (nibble-packed)")
    rng = Random(seed)
    cells = tuple((rng.randrange(palette) << 4) | rng.randrange(shapes)
                  for _ in range(rows * cols))
    return Wedge(rows, cols, cells)


def wedge_col_for(col: int, wedge_cols: int) -> int:
    """Wedge column that full-pattern column ``col`` mirrors."""
    sector, offset = divmod(col, wedge_cols)
    return offset if sector % 2 == 0 else wedge_cols - 1 - offset


def orbit_positions(row: int, wedge_col: int, wedge_cols: int,
                    mirrors: int) -> list:
    """All full-pattern positions symmetric to wedge cell (row, wedge_col)."""
    positions = []
    for sector in range(mirrors):
        offset = wedge_col if sector % 2 == 0 else wedge_cols - 1 - wedge_col
        positions.append((row, sector * wedge_cols + offset))
    return positions


def expand(wedge: Wedge, mirrors: int) -> Pattern:
    """Mirror-expand ``wedge`` into a full pattern with ``mirrors`` sectors."""
    if mirrors <= 0:
        raise ValueError("mirrors must be positive")
    cells = []
    for r in range(wedge.rows):
        for c in range(wedge.cols * mirrors):
            cells.append(wedge.cell(r, wedge_col_for(c, wedge.cols)))
    return Pattern(wedge.rows, wedge.cols, mirrors, tuple(cells))


def generate_pattern(seed, rows: int = 8, wedge_cols: int = 6, mirrors: int = 8,
                     palette: int = 8, shapes: int = 4) -> Pattern:
    return expand(generate_wedge(seed, rows, wedge_cols, palette, shapes), mirrors)


# --------------------------------------------------------------------------
# Encode / decode (wedge-only representation)
# --------------------------------------------------------------------------

def encode_wedge(wedge: Wedge, mirrors: int) -> bytes:
    if mirrors <= 0:
        raise ValueError("mirrors must be positive")
    body = wedge.to_bytes()
    return _HEADER.pack(_MAGIC, wedge.rows, wedge.cols, mirrors,
                        zlib.crc32(body)) + body


def encode(pattern: Pattern) -> bytes:
    """Encode a symmetric pattern as wedge-only bytes.

    Raises ValueError if the pattern is not mirror-symmetric: asymmetric
    content has no wedge representation, and pretending otherwise would be
    silent data loss.
    """
    if not check_symmetry(pattern).is_symmetric:
        raise ValueError(
            "pattern is not mirror-symmetric; it has no wedge-only encoding")
    wedge_cells = tuple(pattern.cell(r, c)
                        for r in range(pattern.rows)
                        for c in range(pattern.wedge_cols))
    return encode_wedge(Wedge(pattern.rows, pattern.wedge_cols, wedge_cells),
                        pattern.mirrors)


def decode(data: bytes) -> Pattern:
    """Decode wedge-only bytes back to the full pattern (exact inverse)."""
    if len(data) < _HEADER.size:
        raise ValueError("truncated kaleidoscope encoding")
    magic, rows, wedge_cols, mirrors, crc = _HEADER.unpack(data[:_HEADER.size])
    if magic != _MAGIC:
        raise ValueError("bad magic: not a kaleidoscope encoding")
    body = data[_HEADER.size:]
    if len(body) != rows * wedge_cols:
        raise ValueError(
            f"body length {len(body)} != rows*wedge_cols {rows * wedge_cols}")
    if zlib.crc32(body) != crc:
        raise ValueError("wedge checksum mismatch")
    return expand(Wedge(rows, wedge_cols, tuple(body)), mirrors)


def pattern_to_bytes(pattern: Pattern) -> bytes:
    """Raw full-pattern bytes (the uncompressed input)."""
    return bytes(pattern.cells)


# --------------------------------------------------------------------------
# Symmetry check, corruption, repair
# --------------------------------------------------------------------------

def _orbit_values(pattern: Pattern, row: int, wedge_col: int) -> list:
    return [pattern.cell(r, c) for r, c in
            orbit_positions(row, wedge_col, pattern.wedge_cols, pattern.mirrors)]


def _majority(values: list) -> int:
    """Most common value; ties break to the earliest sector occurrence."""
    counts = Counter(values)
    best = max(counts.values())
    for v in values:  # sector order, deterministic
        if counts[v] == best:
            return v
    raise AssertionError("unreachable")


def check_symmetry(pattern: Pattern) -> SymmetryReport:
    disagreeing_orbits = 0
    residual = 0
    for r in range(pattern.rows):
        for wc in range(pattern.wedge_cols):
            values = _orbit_values(pattern, r, wc)
            majority = _majority(values)
            bad = sum(1 for v in values if v != majority)
            residual += bad
            if bad:
                disagreeing_orbits += 1
    return SymmetryReport(pattern.rows * pattern.wedge_cols,
                          disagreeing_orbits, residual)


def repair(pattern: Pattern):
    """Majority-vote repair across symmetric copies.

    Returns ``(repaired_pattern, RepairReport)``.  Note the report only
    carries what is observable without ground truth; whether the majority
    was actually right is for the caller/benchmark to judge.
    """
    report = check_symmetry(pattern)
    cells = list(pattern.cells)
    changed = 0
    for r in range(pattern.rows):
        for wc in range(pattern.wedge_cols):
            majority = _majority(_orbit_values(pattern, r, wc))
            for (pr, pc) in orbit_positions(r, wc, pattern.wedge_cols,
                                            pattern.mirrors):
                idx = pr * pattern.cols + pc
                if cells[idx] != majority:
                    cells[idx] = majority
                    changed += 1
    return pattern.with_cells(cells), RepairReport(
        report.residual_cells, report.disagreeing_orbits, changed)


def corrupt_pattern(pattern: Pattern, count: int, seed, palette: int = 8):
    """Flip ``count`` distinct cells to a different colour, seeded.

    Returns ``(corrupted_pattern, positions)`` with positions a tuple of
    flat indices.  ``count`` is clamped to the pattern size.
    """
    rng = Random(seed)
    count = max(0, min(count, pattern.pattern_cells))
    positions = tuple(sorted(rng.sample(range(pattern.pattern_cells), count))) \
        if count else ()
    cells = list(pattern.cells)
    for idx in positions:
        colour, shape = cells[idx] >> 4, cells[idx] & 0x0F
        new_colour = rng.choice([c for c in range(palette) if c != colour]) \
            if palette > 1 else (colour + 1) % 16
        cells[idx] = (new_colour << 4) | shape
    return pattern.with_cells(cells), positions


def drift_pattern(pattern: Pattern, rate: float, seed, palette: int = 8):
    """Drift each cell's colour by one step with probability ``rate``.

    Models imperfect mirrors: copies of a shard drift slightly and
    independently, so symmetry is approximate rather than exact.
    Returns ``(drifted_pattern, positions)``.
    """
    if not 0.0 <= rate <= 1.0:
        raise ValueError("rate must be in 0..1")
    rng = Random(seed)
    cells = list(pattern.cells)
    positions = []
    for idx in range(pattern.pattern_cells):
        if rng.random() < rate:
            colour, shape = cells[idx] >> 4, cells[idx] & 0x0F
            step = rng.choice((-1, 1))
            cells[idx] = (((colour + step) % palette) << 4) | shape
            positions.append(idx)
    return pattern.with_cells(cells), tuple(positions)


def shannon_entropy(cells) -> float:
    """Shannon entropy estimate, bits per cell, over the given cells."""
    cells = list(cells)
    if not cells:
        return 0.0
    n = len(cells)
    return -sum((c / n) * math.log2(c / n) for c in Counter(cells).values())


# --------------------------------------------------------------------------
# Policies, scenarios, benchmark
# --------------------------------------------------------------------------

POLICIES = ("kaleidoscope", "kaleidoscope_no_repair", "direct", "direct_gzip")

SCENARIOS = {
    # Small wedge: header overhead eats most of the mirror saving.
    "small_input": dict(rows=4, wedge_cols=3, mirrors=4, corruption_rate=0.02),
    # Many mirrors: storage barely grows, orbits are large, repair is easy.
    "many_mirrors": dict(rows=8, wedge_cols=6, mirrors=12, corruption_rate=0.02),
    "corruption": dict(rows=8, wedge_cols=6, mirrors=8, corruption_rate=0.05),
    # ~2.8 flips per 8-copy orbit on average: majorities start to fail.
    "heavy_corruption": dict(rows=8, wedge_cols=6, mirrors=8,
                             corruption_rate=0.35),
    # Imperfect symmetry: copies drift by one colour step independently.
    "drift": dict(rows=8, wedge_cols=6, mirrors=8, corruption_rate=0.0,
                  drift_rate=0.08),
}


def _stored_bytes(policy: str, pattern: Pattern) -> int:
    if policy in ("kaleidoscope", "kaleidoscope_no_repair"):
        return len(encode(pattern))
    if policy == "direct":
        return len(pattern_to_bytes(pattern)) + 4  # full pattern + checksum
    if policy == "direct_gzip":
        return len(zlib.compress(pattern_to_bytes(pattern), level=9))
    raise ValueError(f"unknown policy {policy!r}")


def _run_trial(policy: str, original: Pattern, corrupted: Pattern,
               positions: tuple) -> dict:
    """One policy on one corrupted pattern; ground-truth accounting."""
    corrupted_set = set(positions)
    # Observable detection: disagreeing orbits (kaleidoscope) or a checksum
    # mismatch flagging the whole pattern without locating any cell (direct).
    sym = check_symmetry(corrupted)
    disagreeing = set()
    for r in range(corrupted.rows):
        for wc in range(corrupted.wedge_cols):
            if len(set(_orbit_values(corrupted, r, wc))) > 1:
                for (pr, pc) in orbit_positions(r, wc, corrupted.wedge_cols,
                                                corrupted.mirrors):
                    disagreeing.add(pr * corrupted.cols + pc)

    if policy == "kaleidoscope":
        output, _ = repair(corrupted)
        detected = len(corrupted_set & disagreeing)
        detection_event = sym.residual_cells > 0
    elif policy == "kaleidoscope_no_repair":
        output = corrupted
        detected = len(corrupted_set & disagreeing)
        detection_event = sym.residual_cells > 0
    elif policy in ("direct", "direct_gzip"):
        output = corrupted  # checksum/gzip CRC flags it; nothing to repair with
        detected = 0         # located cells: none
        detection_event = len(positions) > 0
    else:
        raise ValueError(f"unknown policy {policy!r}")

    repaired = sum(1 for i in corrupted_set if output.cells[i] == original.cells[i])
    miscorrected = sum(1 for i in range(original.pattern_cells)
                       if i not in corrupted_set
                       and output.cells[i] != original.cells[i])
    return dict(
        stored_bytes=_stored_bytes(policy, original),
        corrupted=len(positions),
        detected=detected,
        repaired=repaired,
        undetected=len(positions) - detected,
        miscorrected=miscorrected,
        residual_cells=sym.residual_cells if policy.startswith("kaleidoscope") else 0,
        detection_event=bool(detection_event and positions),
        exact=output.cells == original.cells,
    )


def run_benchmark(seeds=None, scenarios=None, policies=None) -> dict:
    """Deterministic benchmark; identical seeded demand across policies.

    ``seeds``: int (use range(seeds)) or iterable of seeds (default 20).
    ``scenarios``: iterable of scenario names (default all).
    Returns a JSON-serialisable dict.  Per scenario/policy metrics include
    input_bytes, stored_bytes (totals over trials), compression_ratio,
    pattern_cells, unique_patterns (diversity over seeds), entropy_estimate
    (bits per wedge cell), corrupted, detected, repaired, undetected,
    miscorrected, residual_cells, detection_events, exact_recovery_rate.
    Conservation: detected + undetected == corrupted, always.
    """
    if seeds is None:
        seed_list = list(range(20))
    elif isinstance(seeds, int):
        seed_list = list(range(seeds))
    else:
        seed_list = list(seeds)
    if not seed_list:
        raise ValueError("at least one seed is required")
    scenario_names = list(SCENARIOS) if scenarios is None else list(scenarios)
    policy_names = list(POLICIES) if policies is None else list(policies)
    for name in scenario_names:
        if name not in SCENARIOS:
            raise ValueError(f"unknown scenario {name!r}")
    for name in policy_names:
        if name not in POLICIES:
            raise ValueError(f"unknown policy {name!r}")

    results = {}
    for name in scenario_names:
        params = SCENARIOS[name]
        # Build the identical demand once, then run every policy over it.
        trials = []
        unique = set()
        entropies = []
        for seed in seed_list:
            wedge = generate_wedge(seed, params["rows"], params["wedge_cols"])
            original = expand(wedge, params["mirrors"])
            unique.add(zlib.crc32(pattern_to_bytes(original)))
            entropies.append(shannon_entropy(wedge.cells))
            if params.get("drift_rate"):
                corrupted, positions = drift_pattern(
                    original, params["drift_rate"], f"{name}:{seed}:drift")
            else:
                count = round(params["corruption_rate"] * original.pattern_cells)
                corrupted, positions = corrupt_pattern(
                    original, count, f"{name}:{seed}:corrupt")
            trials.append((original, corrupted, positions))

        per_policy = {}
        for policy in policy_names:
            agg = Counter()
            exact = 0
            detection_events = 0
            for original, corrupted, positions in trials:
                t = _run_trial(policy, original, corrupted, positions)
                for key in ("stored_bytes", "corrupted", "detected", "repaired",
                            "undetected", "miscorrected", "residual_cells"):
                    agg[key] += t[key]
                exact += 1 if t["exact"] else 0
                detection_events += 1 if t["detection_event"] else 0
            input_bytes = trials[0][0].pattern_cells * len(trials)
            per_policy[policy] = dict(
                trials=len(trials),
                input_bytes=input_bytes,
                stored_bytes=agg["stored_bytes"],
                compression_ratio=(input_bytes / agg["stored_bytes"]
                                   if agg["stored_bytes"] else 0.0),
                pattern_cells=trials[0][0].pattern_cells,
                unique_patterns=len(unique),
                diversity_ratio=len(unique) / len(trials),
                entropy_estimate=sum(entropies) / len(entropies),
                corrupted=agg["corrupted"],
                detected=agg["detected"],
                repaired=agg["repaired"],
                undetected=agg["undetected"],
                miscorrected=agg["miscorrected"],
                residual_cells=agg["residual_cells"],
                detection_events=detection_events,
                exact_recoveries=exact,
                exact_recovery_rate=exact / len(trials),
            )
        results[name] = per_policy

    return dict(seeds=seed_list, scenarios=results,
                policies=policy_names)
