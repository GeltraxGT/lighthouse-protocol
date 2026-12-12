import unittest

from lighthouse.sim import benchmark, run_episode


class TestRunEpisode(unittest.TestCase):
    def test_result_shape(self):
        r = run_episode("lighthouse", seed=3, fog=0.45)
        for key in ("strategy", "seed", "fog", "arrived", "wrecked", "ticks",
                    "path_length", "fixes", "mean_fix_error", "false_light_fixes"):
            self.assertIn(key, r)
        self.assertFalse(r["arrived"] and r["wrecked"])

    def test_unknown_strategy_rejected(self):
        with self.assertRaises(ValueError):
            run_episode("teleport")

    def test_determinism_same_seed_same_result(self):
        for strategy in ("direct", "lighthouse", "lighthouse_naive"):
            a = run_episode(strategy, seed=11, fog=0.45, false_lights=2)
            b = run_episode(strategy, seed=11, fog=0.45, false_lights=2)
            self.assertEqual(a, b)

    def test_direct_wrecks_more_than_lighthouse_in_fog(self):
        seeds = range(20)
        direct = [run_episode("direct", seed=s, fog=0.45) for s in seeds]
        light = [run_episode("lighthouse", seed=s, fog=0.45) for s in seeds]
        direct_wrecks = sum(e["wrecked"] for e in direct)
        light_wrecks = sum(e["wrecked"] for e in light)
        self.assertGreater(direct_wrecks, light_wrecks)
        self.assertGreater(
            sum(e["arrived"] for e in light), sum(e["arrived"] for e in direct)
        )

    def test_robust_resists_false_lights_better_than_naive(self):
        seeds = range(20)
        robust = [run_episode("lighthouse", seed=s, fog=0.45, false_lights=2) for s in seeds]
        naive = [run_episode("lighthouse_naive", seed=s, fog=0.45, false_lights=2) for s in seeds]
        self.assertGreaterEqual(
            sum(e["arrived"] for e in robust), sum(e["arrived"] for e in naive)
        )
        robust_err = sum(e["mean_fix_error"] for e in robust) / len(robust)
        naive_err = sum(e["mean_fix_error"] for e in naive) / len(naive)
        self.assertLess(robust_err, naive_err)

    def test_dense_fog_hurts_lighthouse(self):
        foggy = [run_episode("lighthouse", seed=s, fog=0.45) for s in range(20)]
        dense = [run_episode("lighthouse", seed=s, fog=0.85) for s in range(20)]
        self.assertLess(
            sum(e["arrived"] for e in dense), sum(e["arrived"] for e in foggy)
        )


class TestBenchmark(unittest.TestCase):
    def test_benchmark_shape(self):
        b = benchmark(seeds=range(3))
        self.assertEqual(
            set(b), {"clear", "foggy", "dense_fog", "keeper_rotation", "false_lights"}
        )
        for scenario in b.values():
            self.assertEqual(
                set(scenario), {"direct", "lighthouse", "lighthouse_naive"}
            )
            for agg in scenario.values():
                for key in ("arrival_rate", "wreck_rate", "mean_ticks",
                            "mean_path_length", "mean_fix_error"):
                    self.assertIn(key, agg)
                self.assertGreaterEqual(agg["arrival_rate"], 0.0)
                self.assertLessEqual(agg["arrival_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
