# CONTRACT — Lighthouse Protocol (binding for all slices)

Owner confirmation (2026-12-13), relay verbatim to workers:
"I confirm you may go ahead in all ten crazy-slate-6 clones despite the execution-risk check: write and run code, PRs, merge, benchmarks, deploy Pages"

GeltraxGT only. Never Geltrax69. No backdating. Never credentials.
Python 3.10+3.12 stdlib only, unittest. PRs merged only after green CI.

## Idea
Beacons guide lost requests (ships) through fog. Keepers rotate (handover
downtime), beams sweep (a beacon is only observable when its beam points at
you), ships triangulate position from bearings, fog degrades signal range
and bearing accuracy, false lights spoof a charted beacon from a wrong
position to lure ships onto reefs.

## Slice A — core (clone lighthouse-protocol-a, branch slice-a-core)
Files: `lighthouse/__init__.py`, `lighthouse/core.py`, `lighthouse/sim.py`,
`tests/test_core.py`, `tests/test_sim.py`. Closes issue #2.

Required public API (exact names; Slice B depends on them):
- `Beacon(id, x, y, range=60.0, period=12, phase=0.0, keeper_period=0, false_light=False, spoof_id=None)`
  dataclass; `beam_angle(tick)`, `is_lit(tick)` (keeper handover: if
  keeper_period>0, dark for 2 ticks every keeper_period ticks, offset by phase).
- `Reef(x, y, r)` dataclass; `contains(x,y)`.
- `Observation(beacon_id, bearing, distance_est, strength, tick)` dataclass.
- `World(beacons, reefs, fog=0.3, width=200.0, height=120.0)` dataclass with
  `charted()` -> dict id->(x,y) for non-false beacons,
  `observe(x, y, tick, rng)` -> list[Observation]: only lit beacons whose
  beam alignment and fog-attenuated strength pass threshold; bearing noise
  grows as strength falls and fog rises; false lights report `spoof_id`.
- `triangulate(observations, charted, robust=True)` -> `(x,y,used_ids)` or
  None if <2 usable bearings. Least-squares bearing intersection; robust
  mode tries leave-one-out subsets (>=3 obs) and picks lowest residual,
  which should reject a false light. Document limits.
- `run_episode(strategy, seed=42, fog=0.3, false_lights=0, keeper_rotation=False, max_ticks=400)`
  strategy in {"direct","lighthouse","lighthouse_naive"}.
  Deterministic per seed. Ship starts left, harbour right, reefs between.
  Direct: straight line, current drift pushes ship (unknown to it), wreck on reef.
  Lighthouse: dead-reckoning + periodic triangulated fixes (robust), steers
  via safe waypoint(s) around reefs, slows/waits when no fix in thick fog.
  Lighthouse_naive: same but robust=False (false lights poison fixes).
  Returns dict: strategy, seed, fog, arrived (bool), wrecked (bool),
  ticks, path_length, fixes, mean_fix_error, false_light_fixes (fixes whose
  used_ids include a spoofed id accepted / or error>10 — define precisely in
  docstring and keep consistent).
- `benchmark(seeds=range(20))` -> dict scenario -> strategy -> aggregate dict
  with arrival_rate, wreck_rate, mean_ticks (arrived only, else None),
  mean_path_length, mean_fix_error. Scenarios: clear (fog .05), foggy (.45),
  dense_fog (.85), keeper_rotation (fog .45, rotation on),
  false_lights (fog .45, 2 false lights). All three strategies each.
  No fabricated numbers: computed by running episodes.

Tests must cover: beam sweep gating, keeper handover darkness, fog reduces
observations, triangulation exact-ish without noise / None with <2,
robust rejects false light where naive does not, direct wrecks more than
lighthouse in foggy aggregate (tune model until true or report honestly if
not — do not weaken test silently; adjust model parameters instead),
determinism same seed same result, benchmark shape.

## Slice B — SPEC + bench + CLI (clone -b, branch slice-b-spec-bench)
Files: `SPEC.md`, `bench/benchmark.py`, `bin/lighthouse` (executable),
`tests/test_cli.py`. Closes issue #3.
- SPEC.md RFC-style, explicitly not IETF: beacon/keeper/beam model, fog
  attenuation, triangulation, false-light attack + robust rejection,
  keeper rotation/handover, safety (never trust single bearing), honest limits.
- `bin/lighthouse demo|bench` exit 0, usage error exit 2, runtime error 1.
  demo: run a few episodes, print in words. bench: run
  `lighthouse.sim.benchmark()`, write `bench/results.json`, print table.
  If core absent: refuse exit 2 with message, never fabricate results.
  Do NOT commit bench/results.json in slice PR (integration generates it).
- CLI must work from repo root and via ./bin/lighthouse.

## Slice C — demo (clone -c, branch slice-c-demo)
Files: `web/index.html`, `web/lighthouse.js`, `web/style.css` (or inline),
root `index.html` redirect, `tests/test_demo.py`. Closes issue #4.
- Self-contained, zero external resources. Canvas: sea, reefs, harbour,
  beacons with rotating beams, fog overlay, ships navigating (direct vs
  lighthouse toggle), false-light toggle, fog slider, counters in words
  (arrived/wrecked), status text not colour alone, loading state,
  keyboard controls, prefers-reduced-motion, honest "in-browser simulation"
  label. JS mirrors rules qualitatively, not byte-identical to Python.
- tests/test_demo.py: files exist, no external URLs, key labels present.

## Integration (coordinator)
Merge slices after green CI; run real benchmark -> bench/results.json;
screenshots/GIF headless Chromium unique port; full README with numbers +
honest losses; exec-bit fix if API push drops it; fresh-clone tests;
CI green final main; Pages 200 curl.
