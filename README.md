# Lighthouse Protocol

Beacons guide lost requests through fog. Keepers rotate, beams sweep — a
ship only learns where it really is when a beam crosses it — ships
triangulate safe routes from bearings, fog degrades every signal, and
false lights spoof a charted beacon from the wrong position to lure ships
onto reefs.

**Live demo:** https://geltraxgt.github.io/lighthouse-protocol/
**Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not IETF)

![Demo](docs/screenshots/demo.png)
![Beam sweep, false light on](docs/screenshots/beam.gif)

> Simulation. Fog, beams, keepers and ships are a model with chosen
> constants, not a navigation system. Never navigate by it.

## How it works

- **Beacons** at charted positions sweep a rotating beam. A ship observes
  a beacon only when the beam points at it and the fog-attenuated signal
  passes threshold; bearing noise grows as strength falls.
- **Keepers rotate**: during handover a beacon is dark for 2 ticks per
  keeper period, staggered by phase so the whole coast never goes dark.
- **Triangulation**: ships intersect bearings (least squares) to fix
  position, blend with dead reckoning, reject fixes that imply teleporting,
  and steer via safe waypoints around reefs. No fix in thick fog: slow down.
- **False lights** claim a charted beacon's id from a wrong position.
  Robust triangulation tries leave-one-out subsets and drops the bearing
  that doesn't agree with the rest — but only with ≥4 bearings, because
  any 2 rays intersect exactly and 3-bearing subsets tie at zero residual.
  That limit is real and measured below.
- **Direct** ships steer straight at the harbour while an unseen current
  pushes them sideways. That is the baseline the beacons must beat.

## Benchmark (real run, `bench/results.json`, 20 seeds/scenario)

| scenario | direct arrive/wreck | lighthouse arrive/wreck | naive (no rejection) |
|---|---|---|---|
| clear (fog 0.05) | 1.00 / 0.00, 82.8 ticks | 1.00 / 0.00, 97.3 ticks, fix err 0.38 | 1.00, err 0.36 |
| foggy (0.45) | 0.70 / 0.30 | **1.00 / 0.00**, err 1.27 | 1.00, err 1.20 |
| dense fog (0.85) | 0.00 / 1.00 | 0.45 / 0.30, err 2.01 | 0.45 / 0.30 |
| keeper rotation (0.45) | 0.70 / 0.30 | **1.00 / 0.00**, err 1.28 | 1.00, err 1.23 |
| false lights ×2 (0.45) | 0.70 / 0.30 | **0.95 / 0.05**, err 4.30, path 182 | 0.70 / 0.20, err 5.90, path 239 |

Honest reading:

- **In clear weather the beacons are pure overhead** — direct arrives
  just as surely and ~15 ticks sooner. Guidance only pays in fog.
- **Dense fog hurts everyone.** Lighthouse arrival falls to 0.45 (rest
  wreck or time out); beams simply don't reach. No protocol fixes physics.
- **Robust rejection resists false lights, it is not immune**: 0.95 vs
  1.00 clean. Poisoned fixes with fewer than 4 bearings still land.
  Naive triangulation under false lights is worse than no guidance on
  path length (239 vs 169) — trusting a lying beacon costs more than
  trusting nothing.
- **Keeper rotation barely matters here** (fix error 1.27 → 1.28,
  arrival unchanged): staggered handovers plus other beacons cover the
  gap. With fewer beacons it would bite; that regime is untested.

## Run it

```bash
./bin/lighthouse demo    # three ships, same foggy sea, guidance differs
./bin/lighthouse bench   # full benchmark, writes bench/results.json
python3 -m unittest discover -s tests -v
```

Python 3.10+ stdlib only. CLI exit codes: 0 ok, 2 usage/core-absent
(refuses rather than fabricates), 1 runtime error.

## Layout

- `lighthouse/core.py` — beacons, beams, keepers, fog, triangulation
- `lighthouse/sim.py` — episodes, strategies, benchmark
- `SPEC.md` — protocol shape, false-light attack, safety rules, limits
- `web/` — in-browser simulation (mirrors rules qualitatively)
- `CONTRACT.md` — binding slice definitions used to build this

## Honest limits

Toy 2-D sea, scalar fog, chosen-not-fitted constants; bearing-only fixes
(no range, no AIS/GPS analogue); charted positions assumed true — a
compromised chart poisons everything; false lights are static and
unauthenticated-beacon spoofing is discussed in SPEC, not solved;
keeper rotation tested only in the well-covered regime; demo numbers
are not the benchmark.

## Future work

Authenticated beacon signatures, range+bearing fixes, adaptive speed in
fog, sparse-beacon keeper regimes, moving false lights, second
implementation against SPEC.

MIT. Crazy slate 6, GeltraxGT.
