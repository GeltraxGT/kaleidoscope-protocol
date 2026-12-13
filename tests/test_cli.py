"""CLI / bench refusal and argument-handling tests (slice B).

Core-dependent behaviour is conditional: when kaleidoscope.core is
absent (slice A not yet landed) demo/bench/sim and bench/bench.py MUST
refuse with exit 2 and write nothing; when the core is present they
MUST succeed with exit 0. Either way nothing is fabricated.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO_ROOT, "bin", "kaleidoscope")
BENCH = os.path.join(REPO_ROOT, "bench", "bench.py")


def core_present():
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    return importlib.util.find_spec("kaleidoscope.core") is not None \
        if importlib.util.find_spec("kaleidoscope") is not None else False


def run(argv):
    return subprocess.run(
        [sys.executable] + argv,
        capture_output=True, text=True, cwd=REPO_ROOT, timeout=120,
    )


class TestCliArgHandling(unittest.TestCase):
    def test_help_exits_zero_and_names_subcommands(self):
        proc = run([CLI, "--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for name in ("demo", "bench", "sim"):
            self.assertIn(name, proc.stdout)

    def test_subcommand_help_exits_zero(self):
        for name in ("demo", "bench", "sim"):
            proc = run([CLI, name, "--help"])
            self.assertEqual(proc.returncode, 0, (name, proc.stderr))

    def test_no_args_is_usage_error_exit_2(self):
        proc = run([CLI])
        self.assertEqual(proc.returncode, 2)

    def test_unknown_subcommand_is_usage_error_exit_2(self):
        proc = run([CLI, "frobnicate"])
        self.assertEqual(proc.returncode, 2)

    def test_bad_seed_value_is_usage_error_exit_2(self):
        proc = run([CLI, "bench", "--seeds", "0"])
        self.assertEqual(proc.returncode, 2)
        proc = run([CLI, "sim", "--seeds", "not-a-number"])
        self.assertEqual(proc.returncode, 2)

    def test_bench_bad_seed_value_is_usage_error_exit_2(self):
        proc = run([BENCH, "--seeds", "0"])
        self.assertEqual(proc.returncode, 2)

    @unittest.skipUnless(os.name == "posix", "executable bit is POSIX")
    def test_cli_is_executable(self):
        self.assertTrue(os.access(CLI, os.X_OK),
                        "bin/kaleidoscope must have its executable bit set")


class TestCoreRefusalOrSuccess(unittest.TestCase):
    """Exit 2 + no file when core absent; exit 0 when core present."""

    def test_demo(self):
        proc = run([CLI, "demo"])
        if core_present():
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(proc.stdout.strip())
        else:
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("kaleidoscope.core", proc.stderr)

    def test_sim(self):
        proc = run([CLI, "sim", "--seeds", "2"])
        if core_present():
            self.assertEqual(proc.returncode, 0, proc.stderr)
            json.loads(proc.stdout)  # sim prints a JSON aggregate
        else:
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("kaleidoscope.core", proc.stderr)

    def test_cli_bench_writes_only_with_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            proc = run([CLI, "bench", "--seeds", "2", "--out", out])
            if core_present():
                self.assertEqual(proc.returncode, 0, proc.stderr)
                with open(out, encoding="utf-8") as fh:
                    self.assertIsInstance(json.load(fh), dict)
            else:
                self.assertEqual(proc.returncode, 2,
                                 proc.stdout + proc.stderr)
                self.assertIn("kaleidoscope.core", proc.stderr)
                self.assertFalse(os.path.exists(out),
                                 "refusal must not write a results file")

    def test_bench_script_writes_only_with_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            proc = run([BENCH, "--seeds", "2", "--out", out])
            if core_present():
                self.assertEqual(proc.returncode, 0, proc.stderr)
                with open(out, encoding="utf-8") as fh:
                    self.assertIsInstance(json.load(fh), dict)
            else:
                self.assertEqual(proc.returncode, 2,
                                 proc.stdout + proc.stderr)
                self.assertIn("kaleidoscope.core", proc.stderr)
                self.assertFalse(os.path.exists(out),
                                 "refusal must not write a results file")


if __name__ == "__main__":
    unittest.main()
