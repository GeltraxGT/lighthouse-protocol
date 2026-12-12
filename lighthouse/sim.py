"""Episode simulation and benchmark for the Lighthouse Protocol.

A ship crosses a 200x120 sea from the west to a harbour in the east.
Reefs sit just off the direct line; an unknown current pushes the ship
north. Strategies:

- ``direct``: steer straight at the harbour, correcting the believed
  position toward the truth only as fast as visibility allows (landmarks
  in clear air, almost nothing in fog). Fast, but fog + drift = reefs.
- ``lighthouse``: dead-reckoning corrected by periodic triangulated
  fixes (robust), steering via safe waypoints around the reefs, slowing
  when no fix has been available for a while in thick fog.
- ``lighthouse_naive``: same, but fixes use ``robust=False``, so false
  lights poison them.

Deterministic per seed: drift and observation noise use separate RNGs
derived from the seed, so strategies face the same current.
"""
from __future__ import annotations

import math
import random

from .core import Beacon, Reef, World, triangulate

START = (10.0, 60.0)
HARBOUR = (190.0, 60.0)
ARRIVAL_RADIUS = 7.0
# Safe corridor waypoints (clear of every reef by a margin).
WAYPOINTS = [(50.0, 58.0), (92.0, 60.0), (132.0, 58.0), HARBOUR]
REEFS = [Reef(70.0, 84.0, 12.0), Reef(110.0, 36.0, 12.0), Reef(150.0, 84.0, 12.0)]

STRATEGIES = ("direct", "lighthouse", "lighthouse_naive")


def _make_world(fog: float, false_lights: int, keeper_rotation: bool) -> World:
    kp = 20 if keeper_rotation else 0
    beacons = []
    # Two charted rows, south (S) and north (N) of the route.
    for i, bx in enumerate((10.0, 50.0, 90.0, 130.0, 170.0)):
        beacons.append(Beacon(f"S{i+1}", bx, 25.0, range=100.0, period=8,
                              phase=i * 0.9, keeper_period=kp))
    for i, bx in enumerate((30.0, 70.0, 110.0, 150.0, 190.0)):
        beacons.append(Beacon(f"N{i+1}", bx, 95.0, range=100.0, period=8,
                              phase=i * 0.9 + 0.45, keeper_period=kp))
    # False lights: physically displaced from the charted beacon they spoof,
    # placed near the route so their bearings are confidently wrong.
    spoofs = [
        Beacon("F1", 75.0, 92.0, range=100.0, period=8, phase=0.7,
               false_light=True, spoof_id="N3"),
        Beacon("F2", 95.0, 28.0, range=100.0, period=8, phase=3.9,
               false_light=True, spoof_id="S4"),
    ]
    beacons.extend(spoofs[: max(0, min(false_lights, len(spoofs)))])
    return World(beacons=beacons, reefs=list(REEFS), fog=fog)


def _steer(est_x: float, est_y: float, a, b, speed: float, lookahead: float = 12.0):
    """Velocity steering toward a point ``lookahead`` ahead on segment a->b.

    Aiming at a near point on the intended track (rather than a distant
    destination) gives cross-track correction strong enough to fight drift
    -- provided the believed position is accurate, which is the whole game.
    """
    ax, ay = a
    bx, by = b
    seg_x, seg_y = bx - ax, by - ay
    seg_len = math.hypot(seg_x, seg_y) or 1.0
    ux, uy = seg_x / seg_len, seg_y / seg_len
    proj = (est_x - ax) * ux + (est_y - ay) * uy
    aim_dist = min(proj + lookahead, seg_len)
    aim_x, aim_y = ax + ux * aim_dist, ay + uy * aim_dist
    dx, dy = aim_x - est_x, aim_y - est_y
    norm = math.hypot(dx, dy) or 1.0
    return speed * dx / norm, speed * dy / norm, proj >= seg_len - 4.0


def run_episode(
    strategy: str,
    seed: int = 42,
    fog: float = 0.3,
    false_lights: int = 0,
    keeper_rotation: bool = False,
    max_ticks: int = 400,
) -> dict:
    """Run one crossing. Returns a result dict (see module docstring).

    ``false_light_fixes`` is defined precisely as: the number of accepted
    fixes whose position error versus the ship's true position exceeded
    10 world units ("poisoned fixes"). The ship itself cannot observe
    this; it is a scorer-side measure of how often a fix was badly wrong,
    which in the false-lights scenario is overwhelmingly caused by a
    spoofed bearing being accepted.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy: {strategy!r}")
    world = _make_world(fog, false_lights, keeper_rotation)
    charted = world.charted()

    drift_rng = random.Random(seed)
    # Unknown northward current, same for every strategy at this seed.
    drift_y = drift_rng.uniform(0.45, 0.70)
    drift_x = drift_rng.uniform(-0.05, 0.05)
    noise_rng = random.Random(seed + 999_983)

    x, y = START
    est_x, est_y = START  # believed position (dead reckoning / sight)
    waypoint_i = 0
    path_length = 0.0
    fixes = 0
    fix_errors: list[float] = []
    false_light_fixes = 0
    last_fix_tick = -10**9
    arrived = wrecked = False
    tick = 0

    for tick in range(1, max_ticks + 1):
        # --- decide heading from believed position ---
        if strategy == "direct":
            vx, vy, _ = _steer(est_x, est_y, START, HARBOUR, speed=2.2)
        else:
            speed = 1.9
            # Thick fog and no recent fix: slow down rather than blunder on.
            if fog > 0.6 and tick - last_fix_tick > 12:
                speed *= 0.35
            seg_a = START if waypoint_i == 0 else WAYPOINTS[waypoint_i - 1]
            vx, vy, seg_done = _steer(
                est_x, est_y, seg_a, WAYPOINTS[waypoint_i], speed=speed
            )
            if seg_done and waypoint_i < len(WAYPOINTS) - 1:
                waypoint_i += 1

        # --- move: commanded velocity + unknown current ---
        drift = (drift_x, drift_y + 0.10 * math.sin(tick / 25.0))
        x += vx + drift[0]
        y += vy + drift[1]
        path_length += math.hypot(vx + drift[0], vy + drift[1])
        est_x += vx
        est_y += vy

        # --- correct believed position ---
        if strategy == "direct":
            # Visual landmark correction, fading fast as fog rises.
            rate = 0.25 * (1.0 - fog) ** 2
            est_x += rate * (x - est_x)
            est_y += rate * (y - est_y)
        else:
            obs = world.observe(x, y, tick, noise_rng)
            fix = triangulate(obs, charted, robust=(strategy == "lighthouse"))
            if fix is not None:
                fx, fy, _used = fix
                # Plausibility check: reject fixes wildly outside the sea
                # or implausibly far from dead reckoning (a ship cannot
                # teleport). Repeated poisoned fixes can still drag the
                # estimate gradually -- that is the naive failure mode.
                if (
                    -30.0 <= fx <= world.width + 30.0
                    and -30.0 <= fy <= world.height + 30.0
                    and math.hypot(fx - est_x, fy - est_y) <= 18.0
                ):
                    err = math.hypot(fx - x, fy - y)
                    fixes += 1
                    fix_errors.append(err)
                    if err > 10.0:
                        false_light_fixes += 1
                    last_fix_tick = tick
                    est_x = 0.5 * est_x + 0.5 * fx
                    est_y = 0.5 * est_y + 0.5 * fy

        # --- outcomes ---
        if any(r.contains(x, y) for r in world.reefs):
            wrecked = True
            break
        if math.hypot(x - HARBOUR[0], y - HARBOUR[1]) <= ARRIVAL_RADIUS:
            arrived = True
            break
    else:
        tick = max_ticks

    return {
        "strategy": strategy,
        "seed": seed,
        "fog": fog,
        "arrived": arrived,
        "wrecked": wrecked,
        "ticks": tick,
        "path_length": round(path_length, 3),
        "fixes": fixes,
        "mean_fix_error": (sum(fix_errors) / len(fix_errors)) if fix_errors else None,
        "false_light_fixes": false_light_fixes,
    }


SCENARIOS = {
    "clear": {"fog": 0.05},
    "foggy": {"fog": 0.45},
    "dense_fog": {"fog": 0.85},
    "keeper_rotation": {"fog": 0.45, "keeper_rotation": True},
    "false_lights": {"fog": 0.45, "false_lights": 2},
}


def benchmark(seeds=range(20)) -> dict:
    """Run every scenario x strategy over ``seeds`` and aggregate.

    Returns scenario -> strategy -> {arrival_rate, wreck_rate, mean_ticks
    (arrived episodes only, else None), mean_path_length, mean_fix_error
    (None if no fixes)}. All numbers are computed by running episodes.
    """
    seeds = list(seeds)
    results: dict[str, dict[str, dict]] = {}
    for name, kwargs in SCENARIOS.items():
        results[name] = {}
        for strategy in STRATEGIES:
            eps = [run_episode(strategy, seed=s, **kwargs) for s in seeds]
            arrived = [e for e in eps if e["arrived"]]
            fix_errs = [e["mean_fix_error"] for e in eps if e["mean_fix_error"] is not None]
            results[name][strategy] = {
                "arrival_rate": len(arrived) / len(eps) if eps else 0.0,
                "wreck_rate": sum(e["wrecked"] for e in eps) / len(eps) if eps else 0.0,
                "mean_ticks": (sum(e["ticks"] for e in arrived) / len(arrived)) if arrived else None,
                "mean_path_length": (sum(e["path_length"] for e in eps) / len(eps)) if eps else 0.0,
                "mean_fix_error": (sum(fix_errs) / len(fix_errs)) if fix_errs else None,
            }
    return results
