import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / "bin" / "lighthouse"
BENCH = ROOT / "bench" / "benchmark.py"
RESULTS = ROOT / "bench" / "results.json"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def core_present():
    try:
        return importlib.util.find_spec("lighthouse.sim") is not None
    except (ImportError, ValueError):
        return False


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )


class Usage(unittest.TestCase):
    def test_no_args_is_usage_error(self):
        proc = run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("usage", proc.stderr.lower())

    def test_unknown_command_is_usage_error(self):
        proc = run_cli("sail")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("usage", proc.stderr.lower())

    def test_extra_args_is_usage_error(self):
        proc = run_cli("demo", "extra")
        self.assertEqual(proc.returncode, 2)

    def test_help_exits_zero_and_names_commands(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("demo", proc.stdout)
        self.assertIn("bench", proc.stdout)


class CoreAbsentOrPresent(unittest.TestCase):
    def test_demo(self):
        proc = run_cli("demo")
        if core_present():
            self.assertEqual(proc.returncode, 0, proc.stderr)
            # outcomes printed in words, all three strategies
            for word in ("direct", "lighthouse", "lighthouse_naive"):
                self.assertIn(word, proc.stdout)
            self.assertTrue(
                any(w in proc.stdout for w in
                    ("arrived", "wrecked", "did not arrive"))
            )
        else:
            self.assertEqual(proc.returncode, 2)
            self.assertIn("core absent", proc.stderr)
            self.assertNotIn("arrived at the harbour", proc.stdout)

    def test_bench(self):
        existed = RESULTS.exists()
        before = RESULTS.read_bytes() if existed else None
        try:
            proc = run_cli("bench")
            if core_present():
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("arrive", proc.stdout)
                data = json.loads(RESULTS.read_text())
                self.assertIsInstance(data, dict)
                self.assertTrue(data)
                for strategies in data.values():
                    for agg in strategies.values():
                        self.assertIn("arrival_rate", agg)
                        self.assertIn("wreck_rate", agg)
            else:
                self.assertEqual(proc.returncode, 2)
                self.assertIn("core absent", proc.stderr)
                if not existed:
                    self.assertFalse(
                        RESULTS.exists(),
                        "bench must not fabricate results.json without core",
                    )
        finally:
            if existed:
                RESULTS.write_bytes(before)
            elif RESULTS.exists():
                RESULTS.unlink()

    def test_benchmark_script(self):
        existed = RESULTS.exists()
        before = RESULTS.read_bytes() if existed else None
        try:
            proc = subprocess.run(
                [sys.executable, str(BENCH)],
                cwd=ROOT, capture_output=True, text=True, timeout=300,
            )
            if core_present():
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(RESULTS.exists())
            else:
                self.assertEqual(proc.returncode, 2)
                self.assertIn("core absent", proc.stderr)
                if not existed:
                    self.assertFalse(RESULTS.exists())
        finally:
            if existed:
                RESULTS.write_bytes(before)
            elif RESULTS.exists():
                RESULTS.unlink()


class Files(unittest.TestCase):
    def test_cli_and_bench_exist(self):
        self.assertTrue(CLI.exists())
        self.assertTrue(BENCH.exists())

    @unittest.skipUnless(os.access(CLI, os.X_OK),
                         "exec bit dropped (e.g. API push); coordinator fixes")
    def test_cli_directly_executable(self):
        proc = subprocess.run(
            [str(CLI), "--help"], cwd=ROOT,
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("demo", proc.stdout)

    def test_spec_exists_and_disclaims_ietf(self):
        spec = (ROOT / "SPEC.md").read_text()
        self.assertIn("not an IETF", spec)
        self.assertIn("false light", spec.lower())
        self.assertIn("keeper", spec.lower())
        self.assertIn("single bearing", spec.lower())


if __name__ == "__main__":
    unittest.main()
