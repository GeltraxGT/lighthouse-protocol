import math
import random
import unittest

from lighthouse.core import Beacon, Observation, Reef, World, triangulate


def obs_from(beacon_id, bx, by, x, y, tick=0):
    return Observation(beacon_id, math.atan2(y - by, x - bx), math.hypot(x - bx, y - by), 0.9, tick)


class TestBeacon(unittest.TestCase):
    def test_beam_sweep_gating(self):
        # Beacon at origin, beam pointing east at tick 0 (phase 0, period 8).
        b = Beacon("B", 0.0, 0.0, range=100.0, period=8, phase=0.0)
        world = World([b], [], fog=0.0)
        rng = random.Random(1)
        east = world.observe(50.0, 0.0, tick=0, rng=rng)
        self.assertEqual(len(east), 1)  # beam points at the ship
        # Half a period later the beam points west: ship to the east is dark.
        dark = world.observe(50.0, 0.0, tick=4, rng=rng)
        self.assertEqual(dark, [])

    def test_beam_angle_wraps(self):
        b = Beacon("B", 0.0, 0.0, period=8, phase=0.0)
        self.assertAlmostEqual(b.beam_angle(0), 0.0)
        self.assertAlmostEqual(b.beam_angle(2), math.pi / 2)
        self.assertAlmostEqual(b.beam_angle(8), 0.0)

    def test_keeper_handover_darkness(self):
        b = Beacon("B", 0.0, 0.0, period=8, phase=0.0, keeper_period=20)
        dark = [t for t in range(20) if not b.is_lit(t)]
        self.assertEqual(len(dark), 2)  # dark 2 ticks per keeper period
        self.assertTrue(all(b.is_lit(t) for t in range(20, 38) if t % 20 >= 2))
        # No rotation configured: always lit.
        always = Beacon("C", 0.0, 0.0, keeper_period=0)
        self.assertTrue(all(always.is_lit(t) for t in range(50)))
        # Different phases hand over at different times (staggered).
        other = Beacon("D", 0.0, 0.0, phase=math.pi, keeper_period=20)
        other_dark = [t for t in range(20) if not other.is_lit(t)]
        self.assertNotEqual(dark, other_dark)

    def test_reef_contains(self):
        r = Reef(10.0, 10.0, 5.0)
        self.assertTrue(r.contains(10.0, 10.0))
        self.assertTrue(r.contains(15.0, 10.0))
        self.assertFalse(r.contains(16.0, 10.0))


class TestWorldObserve(unittest.TestCase):
    def _world(self, fog):
        beacons = []
        for i, bx in enumerate((10.0, 50.0, 90.0, 130.0, 170.0)):
            beacons.append(Beacon(f"S{i+1}", bx, 25.0, range=100.0, period=8, phase=i * 0.9))
        for i, bx in enumerate((30.0, 70.0, 110.0, 150.0, 190.0)):
            beacons.append(Beacon(f"N{i+1}", bx, 95.0, range=100.0, period=8, phase=i * 0.9 + 0.45))
        return World(beacons, [], fog=fog)

    def test_fog_reduces_observations(self):
        counts = {}
        for fog in (0.05, 0.85):
            world = self._world(fog)
            rng = random.Random(7)
            counts[fog] = sum(
                len(world.observe(10.0 + 0.9 * t, 60.0, t, rng)) for t in range(200)
            )
        self.assertLess(counts[0.85], counts[0.05])

    def test_charted_excludes_false_lights_and_spoof_id_reported(self):
        genuine = Beacon("N3", 110.0, 95.0, range=100.0, period=8, phase=0.0)
        false = Beacon("F1", 75.0, 92.0, range=100.0, period=8, phase=0.0,
                       false_light=True, spoof_id="N3")
        world = World([genuine, false], [], fog=0.0)
        self.assertEqual(world.charted(), {"N3": (110.0, 95.0)})
        # Ship east of the false light, beam east at tick 0: it reports N3.
        seen = world.observe(95.0, 92.0, tick=0, rng=random.Random(1))
        ids = [o.beacon_id for o in seen]
        self.assertIn("N3", ids)
        self.assertNotIn("F1", ids)


class TestTriangulate(unittest.TestCase):
    CHARTED = {"A": (0.0, 0.0), "B": (100.0, 0.0), "C": (50.0, 100.0), "D": (0.0, 100.0)}

    def _exact_obs(self, x=40.0, y=35.0):
        return [obs_from(bid, bx, by, x, y) for bid, (bx, by) in self.CHARTED.items()]

    def test_exact_without_noise(self):
        fix = triangulate(self._exact_obs(), self.CHARTED)
        self.assertIsNotNone(fix)
        self.assertAlmostEqual(fix[0], 40.0, places=6)
        self.assertAlmostEqual(fix[1], 35.0, places=6)

    def test_none_with_fewer_than_two(self):
        self.assertIsNone(triangulate([], self.CHARTED))
        self.assertIsNone(triangulate(self._exact_obs()[:1], self.CHARTED))
        # Unknown ids are unusable.
        bogus = [obs_from("ZZZ", 0.0, 0.0, 40.0, 35.0)] * 3
        self.assertIsNone(triangulate(bogus, self.CHARTED))

    def test_robust_rejects_false_light_naive_does_not(self):
        # Genuine bearings from A, B, C to ship at (40, 35), plus a false
        # light spoofing D: physically at (60, 20), charted at (0, 100).
        obs = [obs_from(bid, *self.CHARTED[bid], 40.0, 35.0) for bid in "ABC"]
        obs.append(obs_from("D", 60.0, 20.0, 40.0, 35.0))
        robust = triangulate(obs, self.CHARTED, robust=True)
        naive = triangulate(obs, self.CHARTED, robust=False)
        robust_err = math.hypot(robust[0] - 40.0, robust[1] - 35.0)
        naive_err = math.hypot(naive[0] - 40.0, naive[1] - 35.0)
        self.assertLess(robust_err, 1.0)
        self.assertNotIn("D", robust[2])
        self.assertGreater(naive_err, 5.0)
        self.assertIn("D", naive[2])


if __name__ == "__main__":
    unittest.main()
