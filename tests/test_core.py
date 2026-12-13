import json
import unittest

from kaleidoscope import (
    POLICIES, SCENARIOS, Pattern, Wedge, check_symmetry, corrupt_pattern,
    decode, drift_pattern, encode, encode_wedge, expand, generate_pattern,
    generate_wedge, orbit_positions, pattern_to_bytes, repair,
    run_benchmark, shannon_entropy, wedge_col_for,
)
from kaleidoscope.core import _HEADER

METRIC_KEYS = {
    "input_bytes", "stored_bytes", "compression_ratio", "pattern_cells",
    "unique_patterns", "entropy_estimate", "corrupted", "detected",
    "repaired", "undetected", "exact_recovery_rate",
}


class TestGenerationAndExpansion(unittest.TestCase):
    def test_deterministic_given_seed(self):
        self.assertEqual(generate_wedge(7), generate_wedge(7))
        self.assertEqual(generate_pattern(7, mirrors=6),
                         generate_pattern(7, mirrors=6))

    def test_different_seeds_differ(self):
        self.assertNotEqual(generate_wedge(1).cells, generate_wedge(2).cells)

    def test_shards_carry_position_colour_shape(self):
        wedge = generate_wedge(3, rows=2, cols=3)
        shards = wedge.shards
        self.assertEqual(len(shards), 6)
        for shard in shards:
            self.assertEqual(shard.value, wedge.cell(shard.row, shard.col))
            self.assertTrue(0 <= shard.colour < 8)
            self.assertTrue(0 <= shard.shape < 4)

    def test_expansion_dimensions_for_mirror_counts(self):
        wedge = generate_wedge(0, rows=8, cols=6)
        for mirrors in (4, 6, 8, 12):
            pattern = expand(wedge, mirrors)
            self.assertEqual(pattern.cols, 6 * mirrors)
            self.assertEqual(pattern.pattern_cells, 8 * 6 * mirrors)

    def test_mirror_symmetry_holds(self):
        for mirrors in (4, 6, 8, 12):
            pattern = generate_pattern(11, mirrors=mirrors)
            report = check_symmetry(pattern)
            self.assertTrue(report.is_symmetric)
            self.assertEqual(report.residual_cells, 0)
            # Every orbit is unanimous and equals its wedge cell.
            wedge = generate_wedge(11)
            for r in range(wedge.rows):
                for wc in range(wedge.cols):
                    values = {pattern.cell(pr, pc) for pr, pc in
                              orbit_positions(r, wc, wedge.cols, mirrors)}
                    self.assertEqual(values, {wedge.cell(r, wc)})

    def test_odd_sectors_are_reflected(self):
        wedge = Wedge(1, 3, (10, 20, 30))
        pattern = expand(wedge, 4)
        self.assertEqual(pattern.cells,
                         (10, 20, 30, 30, 20, 10, 10, 20, 30, 30, 20, 10))
        self.assertEqual([wedge_col_for(c, 3) for c in range(6)],
                         [0, 1, 2, 2, 1, 0])

    def test_orbit_size_equals_mirrors(self):
        for mirrors in (4, 6, 8, 12):
            self.assertEqual(len(orbit_positions(0, 2, 6, mirrors)), mirrors)

    def test_invalid_params_rejected(self):
        with self.assertRaises(ValueError):
            generate_wedge(0, palette=17)
        with self.assertRaises(ValueError):
            expand(generate_wedge(0), 0)
        with self.assertRaises(ValueError):
            Wedge(2, 2, (1, 2, 3))
        with self.assertRaises(ValueError):
            Pattern(1, 2, 4, (1, 2, 3))


class TestEncodeDecode(unittest.TestCase):
    def test_round_trip_exact_all_mirror_counts(self):
        for mirrors in (4, 6, 8, 12):
            for seed in range(5):
                pattern = generate_pattern(seed, mirrors=mirrors)
                encoded = encode(pattern)
                self.assertEqual(decode(encoded), pattern)
                self.assertEqual(encode(decode(encoded)), encoded)

    def test_encoded_is_wedge_only(self):
        pattern = generate_pattern(0, rows=8, wedge_cols=6, mirrors=12)
        encoded = encode(pattern)
        self.assertEqual(len(encoded), _HEADER.size + 8 * 6)
        self.assertLess(len(encoded), len(pattern_to_bytes(pattern)))

    def test_encode_wedge_matches_encode(self):
        wedge = generate_wedge(5)
        self.assertEqual(encode_wedge(wedge, 8), encode(expand(wedge, 8)))

    def test_encode_refuses_asymmetric_pattern(self):
        pattern = generate_pattern(0, mirrors=8)
        corrupted, _ = corrupt_pattern(pattern, 1, seed=99)
        with self.assertRaises(ValueError):
            encode(corrupted)

    def test_decode_rejects_garbage(self):
        good = encode(generate_pattern(0))
        with self.assertRaises(ValueError):
            decode(b"")
        with self.assertRaises(ValueError):
            decode(b"XXXX" + good[4:])
        with self.assertRaises(ValueError):
            decode(good[:-1])          # truncated body
        with self.assertRaises(ValueError):
            decode(good + b"\x00")     # overlong body
        flipped = bytearray(good)
        flipped[-1] ^= 0xFF
        with self.assertRaises(ValueError):
            decode(bytes(flipped))     # checksum mismatch


class TestCorruptionAndRepair(unittest.TestCase):
    def test_corruption_flips_distinct_cells(self):
        pattern = generate_pattern(0, mirrors=8)
        corrupted, positions = corrupt_pattern(pattern, 20, seed=1)
        self.assertEqual(len(positions), 20)
        self.assertEqual(len(set(positions)), 20)
        for idx in positions:
            self.assertNotEqual(corrupted.cells[idx], pattern.cells[idx])
        for idx in range(pattern.pattern_cells):
            if idx not in positions:
                self.assertEqual(corrupted.cells[idx], pattern.cells[idx])

    def test_corruption_deterministic_and_clamped(self):
        pattern = generate_pattern(0)
        self.assertEqual(corrupt_pattern(pattern, 10, seed=2),
                         corrupt_pattern(pattern, 10, seed=2))
        _, positions = corrupt_pattern(pattern, 10 ** 6, seed=2)
        self.assertEqual(len(positions), pattern.pattern_cells)
        same, none = corrupt_pattern(pattern, 0, seed=2)
        self.assertEqual((same, none), (pattern, ()))

    def test_symmetry_check_detects_single_flip(self):
        pattern = generate_pattern(0, mirrors=8)
        corrupted, _ = corrupt_pattern(pattern, 1, seed=3)
        report = check_symmetry(corrupted)
        self.assertFalse(report.is_symmetric)
        self.assertEqual(report.disagreeing_orbits, 1)
        self.assertEqual(report.residual_cells, 1)

    def test_majority_repair_restores_light_corruption(self):
        for seed in range(10):
            pattern = generate_pattern(seed, mirrors=8)
            corrupted, _ = corrupt_pattern(pattern, 15, seed=100 + seed)
            repaired, report = repair(corrupted)
            self.assertEqual(repaired, pattern)
            self.assertEqual(report.changed_cells, 15)
            self.assertTrue(check_symmetry(repaired).is_symmetric)

    def test_repair_of_clean_pattern_is_noop(self):
        pattern = generate_pattern(0)
        repaired, report = repair(pattern)
        self.assertEqual(repaired, pattern)
        self.assertEqual(report.changed_cells, 0)

    def test_unanimous_corruption_is_undetectable(self):
        # Flip every copy of one wedge cell to the same wrong value: the
        # orbit still agrees with itself, so symmetry sees nothing.  This
        # is the honest blind spot, asserted rather than hidden.
        pattern = generate_pattern(0, mirrors=8)
        cells = list(pattern.cells)
        wrong = ((pattern.cell(0, 0) >> 4) + 1) % 8 << 4 | (pattern.cell(0, 0) & 0x0F)
        for r, c in orbit_positions(0, 0, pattern.wedge_cols, pattern.mirrors):
            cells[r * pattern.cols + c] = wrong
        corrupted = pattern.with_cells(cells)
        self.assertTrue(check_symmetry(corrupted).is_symmetric)
        repaired, _ = repair(corrupted)
        self.assertNotEqual(repaired, pattern)

    def test_majority_can_be_wrong_under_heavy_corruption(self):
        # 5 of 8 copies flipped to the same wrong value: majority vote
        # miscorrects the 3 clean copies.  Repair is not magic.
        pattern = generate_pattern(0, mirrors=8)
        cells = list(pattern.cells)
        wrong = ((pattern.cell(0, 0) >> 4) + 1) % 8 << 4 | (pattern.cell(0, 0) & 0x0F)
        orbit = orbit_positions(0, 0, pattern.wedge_cols, pattern.mirrors)
        for r, c in orbit[:5]:
            cells[r * pattern.cols + c] = wrong
        repaired, _ = repair(pattern.with_cells(cells))
        self.assertNotEqual(repaired, pattern)
        self.assertTrue(check_symmetry(repaired).is_symmetric)

    def test_drift_breaks_symmetry_and_repair_mostly_restores(self):
        pattern = generate_pattern(0, mirrors=8)
        drifted, positions = drift_pattern(pattern, 0.08, seed=4)
        self.assertTrue(positions)
        self.assertFalse(check_symmetry(drifted).is_symmetric)
        repaired, _ = repair(drifted)
        restored = sum(1 for i in positions
                       if repaired.cells[i] == pattern.cells[i])
        self.assertGreaterEqual(restored, len(positions) * 0.9)
        with self.assertRaises(ValueError):
            drift_pattern(pattern, 1.5, seed=4)

    def test_entropy_estimate(self):
        self.assertEqual(shannon_entropy([5, 5, 5]), 0.0)
        self.assertAlmostEqual(shannon_entropy([0, 1]), 1.0)
        self.assertEqual(shannon_entropy([]), 0.0)


class TestBenchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_benchmark(seeds=range(10))

    def test_structure_and_metric_keys(self):
        self.assertEqual(set(self.result["scenarios"]), set(SCENARIOS))
        for per_policy in self.result["scenarios"].values():
            self.assertEqual(set(per_policy), set(POLICIES))
            for metrics in per_policy.values():
                self.assertTrue(METRIC_KEYS <= set(metrics))

    def test_json_serialisable_and_deterministic(self):
        json.dumps(self.result)
        self.assertEqual(run_benchmark(seeds=range(10)), self.result)

    def test_accounting_conservation(self):
        for per_policy in self.result["scenarios"].values():
            for m in per_policy.values():
                self.assertEqual(m["detected"] + m["undetected"], m["corrupted"])
                self.assertLessEqual(m["repaired"], m["corrupted"])
                self.assertTrue(0.0 <= m["exact_recovery_rate"] <= 1.0)

    def test_identical_demand_across_policies(self):
        for per_policy in self.result["scenarios"].values():
            corrupted = {m["corrupted"] for m in per_policy.values()}
            inputs = {m["input_bytes"] for m in per_policy.values()}
            self.assertEqual(len(corrupted), 1)
            self.assertEqual(len(inputs), 1)

    def test_kaleidoscope_compresses_and_repairs(self):
        m = self.result["scenarios"]["corruption"]["kaleidoscope"]
        self.assertGreater(m["compression_ratio"], 4.0)
        self.assertEqual(m["exact_recovery_rate"], 1.0)
        self.assertEqual(m["repaired"], m["corrupted"])
        self.assertEqual(m["undetected"], 0)

    def test_no_repair_ablation_detects_but_does_not_fix(self):
        m = self.result["scenarios"]["corruption"]["kaleidoscope_no_repair"]
        self.assertGreater(m["detected"], 0)
        self.assertEqual(m["repaired"], 0)
        self.assertEqual(m["exact_recovery_rate"], 0.0)

    def test_direct_locates_nothing_and_stores_more(self):
        scen = self.result["scenarios"]["corruption"]
        self.assertEqual(scen["direct"]["detected"], 0)
        self.assertEqual(scen["direct"]["repaired"], 0)
        self.assertGreater(scen["direct"]["detection_events"], 0)
        self.assertGreater(scen["direct"]["stored_bytes"],
                           scen["kaleidoscope"]["stored_bytes"])

    def test_direct_gzip_is_a_real_baseline(self):
        scen = self.result["scenarios"]["many_mirrors"]
        # Repetitive patterns gzip well; the baseline must not be a strawman.
        self.assertGreater(scen["direct_gzip"]["compression_ratio"], 2.0)
        self.assertEqual(scen["direct_gzip"]["repaired"], 0)

    def test_heavy_corruption_loses_exact_recovery(self):
        m = self.result["scenarios"]["heavy_corruption"]["kaleidoscope"]
        self.assertLess(m["exact_recovery_rate"], 1.0)
        self.assertLess(m["repaired"], m["corrupted"])

    def test_small_input_header_overhead_visible(self):
        small = self.result["scenarios"]["small_input"]["kaleidoscope"]
        many = self.result["scenarios"]["many_mirrors"]["kaleidoscope"]
        self.assertLess(small["compression_ratio"], many["compression_ratio"])
        self.assertLess(small["compression_ratio"], 4.0)  # mirrors=4, minus header

    def test_diversity_over_seeds(self):
        m = self.result["scenarios"]["corruption"]["kaleidoscope"]
        self.assertEqual(m["unique_patterns"], 10)
        self.assertEqual(m["diversity_ratio"], 1.0)
        dup = run_benchmark(seeds=[1, 1, 1], scenarios=["corruption"])
        self.assertEqual(
            dup["scenarios"]["corruption"]["kaleidoscope"]["unique_patterns"], 1)

    def test_seed_and_scenario_selection(self):
        result = run_benchmark(seeds=3, scenarios=["drift"],
                               policies=["kaleidoscope"])
        self.assertEqual(result["seeds"], [0, 1, 2])
        self.assertEqual(set(result["scenarios"]), {"drift"})
        with self.assertRaises(ValueError):
            run_benchmark(seeds=[])
        with self.assertRaises(ValueError):
            run_benchmark(scenarios=["nope"])
        with self.assertRaises(ValueError):
            run_benchmark(policies=["nope"])


if __name__ == "__main__":
    unittest.main()
