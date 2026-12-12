# Lighthouse Protocol — Specification

```
Title:    Lighthouse Protocol: beacon-guided navigation through fog,
          with keeper rotation and false-light rejection
Author:   GeltraxGT
Status:   Experimental simulation specification (see Section 1.1)
Date:     2026-12-13
```

## Abstract

The Lighthouse Protocol is a simulation model in which a ship (a lost
request) crosses a foggy sea from a start point to a harbour, guided by
charted beacons. Each beacon sweeps a rotating beam, so it is only
observable when its beam points at the ship; keepers rotate, so a beacon
periodically goes dark during handover; fog attenuates signal strength and
degrades bearing accuracy; and false lights spoof a charted beacon's
identity from a wrong position to lure ships onto reefs. A ship estimates
its position by triangulating bearings from two or more beacons, using a
robust leave-one-out estimator that can reject a single false light, and
steers via safe waypoints around reefs. This document specifies the model,
the navigation strategies, the false-light attack and its mitigation,
safety requirements, the benchmark scenarios, and the command-line
interface. It also states the model's honest limits.

## 1. Introduction

### 1.1. Status of this document

This document is written in the style of an RFC for readability. It is
**not an IETF document, not an RFC, and has no standards status of any
kind**. It has not been reviewed by the IETF, the IRTF, or any standards
body, and it must not be cited as one. It specifies a toy simulation built
for study and demonstration. Nothing in it is suitable for real navigation,
real safety-of-life systems, or real network routing.

### 1.2. Motivation

Many guidance systems share a shape: fixed, trusted landmarks emit signals;
a moving agent observes those signals intermittently and noisily; the
environment degrades observation; and an attacker can imitate a landmark.
Lighthouses make that shape concrete and visual: sweeping beams make
observation intermittent, keeper rotation makes landmarks periodically
unavailable, fog makes observations noisy and short-ranged, and a false
light is a spoofing attack with a physical cost (a reef). The protocol
exists to make those trade-offs measurable in a small, deterministic
simulation rather than to propose a deployable system.

### 1.3. Requirements language

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT",
"SHOULD", "SHOULD NOT", "RECOMMENDED", "MAY", and "OPTIONAL" in this
document are to be interpreted as described in RFC 2119 / RFC 8174 when, and
only when, they appear in all capitals. (That citation is for the meaning of
the words only; it does not make this document an IETF publication.)

### 1.4. Scope

This specification covers:

- the world, beacon, reef, and observation model (Section 3);
- beam sweep and keeper handover (Section 4);
- fog attenuation and bearing noise (Section 5);
- triangulation, including robust false-light rejection (Section 6);
- the false-light attack (Section 7);
- navigation strategies (Section 8);
- safety requirements (Section 9);
- benchmark scenarios and reporting (Section 10);
- the command-line interface (Section 11);
- security considerations and honest limits (Sections 12 and 13).

It does not cover any wire format, radio behaviour, cryptography, or real
maritime practice. There is no packet format because there are no packets:
observations are values inside one simulation process.

## 2. Terminology

- **Ship**: the navigating agent. It starts on the left of the world and
  must reach the harbour on the right. It does not know its true position;
  it dead-reckons and corrects with triangulated fixes.
- **Harbour**: the destination region on the right side of the world.
- **Beacon**: a fixed light with a charted identity and position. A beacon
  sweeps a beam and is observable only when lit and aligned (Section 4).
- **Chart**: the ship's trusted map of beacon identity to position. Only
  genuine (non-false) beacons appear in the chart.
- **Keeper**: the (modelled) operator of a beacon. Keepers rotate on a
  period; during handover the beacon is dark (Section 4.2).
- **Beam**: the direction a beacon's light points at a given tick. The beam
  rotates with the beacon's period and phase.
- **Fog**: a scalar in [0, 1] describing how much the environment attenuates
  signals and corrupts bearings. 0 is clear; 1 is maximally dense.
- **Observation**: one ship-side measurement of one beacon at one tick:
  the claimed beacon identity, a noisy bearing, an estimated distance, a
  signal strength, and the tick.
- **Fix**: a position estimate produced by triangulating two or more
  observations against the chart, together with the identities used.
- **Reef**: a circular hazard. A ship whose true position enters a reef is
  wrecked.
- **False light**: an attacker-controlled light at a position that is not
  the charted position of the beacon it imitates. It reports the spoofed
  beacon's identity. It is not in the chart at its true position.
- **Tick**: one discrete simulation step. All timing (beam sweep, handover,
  movement) is expressed in ticks.
- **Episode**: one simulated crossing under one strategy, one seed, and one
  set of conditions, ending in arrival, wreck, or tick exhaustion.

## 3. Model

### 3.1. World

The world is a rectangle, by default 200 units wide and 120 units high,
containing beacons, reefs, a start region on the left, and a harbour on the
right, with reefs between start and harbour. A fog value applies to the
whole world for an episode. The world exposes:

- `charted()`: a mapping from beacon identity to charted `(x, y)` position
  for genuine beacons only. False lights MUST NOT appear in the chart at
  their true positions; the chart is what the ship trusts.
- `observe(x, y, tick, rng)`: the list of observations available to a ship
  at true position `(x, y)` at `tick`, drawn using the supplied random
  generator. Determinism (Section 3.5) depends on all randomness flowing
  through seeded generators.

### 3.2. Beacon

A beacon has:

| Field           | Meaning                                             | Default |
|-----------------|-----------------------------------------------------|---------|
| `id`            | identity claimed in observations                    | —       |
| `x`, `y`        | true position                                       | —       |
| `range`         | nominal signal range in world units                 | 60.0    |
| `period`        | beam rotation period in ticks                       | 12      |
| `phase`         | beam/handover phase offset                          | 0.0     |
| `keeper_period` | keeper rotation period in ticks; 0 disables rotation| 0       |
| `false_light`   | whether this light is an attacker imitation         | false   |
| `spoof_id`      | charted identity a false light imitates, if any     | none    |

A genuine beacon's `id` is its charted identity. A false light reports its
`spoof_id` in observations, so the ship cannot distinguish it from the
genuine beacon by identity alone (Section 7).

### 3.3. Reef

A reef is a circle `(x, y, r)`. `contains(x, y)` reports whether a point
lies inside it. Reefs are hazards, not obstacles that block movement: a
ship that enters a reef is wrecked, and the episode ends.

### 3.4. Observation

An observation carries `beacon_id` (the claimed identity — for a false
light, the spoofed identity), `bearing` (noisy direction from ship to the
light's true position), `distance_est` (estimated distance), `strength`
(received signal strength after fog attenuation), and `tick`. An
observation is evidence, not truth: its bearing is noisy (Section 5) and
its identity may be spoofed (Section 7).

### 3.5. Determinism

An episode MUST be deterministic for a given strategy, seed, and condition
set: the same inputs produce the same outcome, path, and fix statistics.
Benchmarks (Section 10) rely on this to compare strategies on identical
conditions. Implementations MUST NOT seed from wall-clock time, process
identity, or any other unrecorded source inside an episode.

## 4. Beams and keepers

### 4.1. Beam sweep

Each beacon's beam rotates with its `period`, offset by its `phase`:
`beam_angle(tick)` gives the beam direction at a tick. A beacon is only
observable when its beam points sufficiently close to the ship — a ship
outside the sweep at that tick receives no observation from that beacon,
however close or clear the air. Sweep gating is what makes observation
intermittent even in clear weather, and it means a ship may need to wait
ticks for a usable set of bearings. Different phases stagger beacons so
that, in a well-charted sea, some beacons are aligned at most ticks; a
chart that aligns all beacons simultaneously creates predictable blind
intervals and SHOULD be avoided.

### 4.2. Keeper rotation and handover

When `keeper_period > 0`, the beacon's keeper rotates: the beacon is dark
for 2 ticks in every `keeper_period` ticks, with the dark window offset by
the beacon's phase. `is_lit(tick)` reports whether the beacon is lit at a
tick, accounting for handover darkness. A dark beacon emits no observation,
regardless of beam alignment, distance, or fog.

Handover is a planned, honest outage — distinct from fog (environmental)
and from a false light (adversarial). Its protocol consequence is that
availability is periodic and partially predictable: a ship that cannot get
a fix now may get one after handover ends, which is one reason the
navigation strategy slows or waits rather than guessing (Section 8). Phase
offsets SHOULD stagger handovers across beacons so the whole chart does not
go dark at once; the benchmark's keeper-rotation scenario (Section 10)
measures how much arrival and wreck rates degrade when rotation is on.

## 5. Fog attenuation and bearing noise

Fog degrades observation in two ways:

1. **Attenuation.** Received strength falls with distance and with fog. An
   observation is only produced when the beacon is lit (Section 4.2), its
   beam is aligned with the ship (Section 4.1), and its fog-attenuated
   strength passes a detection threshold. Raising fog therefore shrinks
   each beacon's effective range below its nominal `range` and reduces the
   number of observations available at any tick.
2. **Bearing noise.** The reported bearing is the true bearing plus noise
   whose magnitude grows as strength falls and as fog rises. A strong,
   clear observation is nearly exact; a weak observation at the edge of
   detection in dense fog can be badly wrong.

The exact attenuation curve, detection threshold, and noise distribution
are implementation-defined parameters of the simulation; they MUST preserve
the qualitative contract above (more fog ⇒ fewer observations and noisier
bearings; more distance ⇒ weaker strength), because the benchmark
scenarios and the strategy comparison are only meaningful under it.
Distance estimates are likewise estimates, not measurements of record, and
triangulation (Section 6) is specified on bearings, not on distance.

## 6. Triangulation

### 6.1. Bearing intersection

`triangulate(observations, charted, robust=True)` estimates the ship's
position from observations and the chart. Each usable observation defines
a ray from the charted position of its claimed beacon identity along the
reverse of the observed bearing; the ship lies near the intersection of
those rays. The estimator is a least-squares bearing intersection: it finds
the point minimising the squared perpendicular residuals to the bearing
lines. It returns `(x, y, used_ids)` — the estimated position and the
identities actually used — or `None` when fewer than two usable bearings
are available. An observation whose claimed identity is not in the chart is
not usable.

Two bearings are the minimum for a fix, and even then the geometry matters:
nearly parallel bearing lines (beacons in nearly the same direction from
the ship) make the intersection ill-conditioned, so small bearing noise
becomes large position error. Implementations SHOULD treat such fixes as
low-confidence; consumers MUST NOT treat any fix as exact (Section 9).

### 6.2. Robust mode and false-light rejection

With `robust=True` and at least three observations, the estimator tries
leave-one-out subsets — the full set and each subset with one observation
removed — and selects the solution with the lowest residual. A single false
light contributes a bearing line through the wrong charted position, which
is inconsistent with the genuine bearings; removing it drops the residual
sharply, so the robust estimator rejects it and the returned `used_ids`
exclude the spoofed identity. With `robust=False` (naive mode), all
observations are used and a false light poisons the fix, pulling the
estimated position toward wherever the attacker wants the ship to believe
it is.

Robust rejection has hard limits, stated plainly:

- It needs at least three observations. With exactly two, one of which is
  false, there is no inconsistency to detect: both lines intersect
  somewhere, and the fix is simply wrong.
- Leave-one-out rejects **one** bad observation. Two or more false lights,
  or a false light combined with a very noisy genuine bearing, can defeat
  it — the lowest-residual subset may be the wrong one.
- If the false light's bearing happens to be consistent with the genuine
  bearings (for example, it lies near the line through the charted position
  and the ship), its residual is small and it will not be rejected; in that
  geometry it also does little damage, but the protocol cannot distinguish
  "harmless" from "lucky".
- Residual is a consistency check, not authentication. Nothing in an
  observation proves who emitted it (Section 12).

## 7. The false-light attack

A false light is placed at a position chosen by the attacker — typically so
that a ship trusting its bearing steers onto a reef — and reports the
identity (`spoof_id`) of a charted beacon. To the ship, its observations
are indistinguishable in form from the genuine beacon's: same identity,
plausible strength, a bearing that is accurate *to the false light's true
position* but interpreted against the charted position. The attack
therefore does not corrupt measurements; it corrupts the mapping from
identity to position that triangulation relies on.

Defences, in order of strength:

1. **Never trust a single bearing** (Section 9). One bearing constrains the
   ship to a line, and a false light chooses that line.
2. **Require redundancy.** Fixes from three or more observations can be
   consistency-checked; fixes from two cannot (Section 6.2).
3. **Robust estimation.** Leave-one-out rejection (Section 6.2) removes a
   single inconsistent bearing, which is exactly the signature of one false
   light among genuine ones.
4. **Plausibility over time.** A fix that disagrees wildly with dead
   reckoning and the previous fix SHOULD be distrusted even if its residual
   is low. (The simulation's strategies implement this only insofar as
   their steering tolerates fix error; it is stated here as a protocol
   requirement, not claimed as fully implemented.)

The naive strategy (Section 8) exists to measure the attack: it navigates
exactly like the robust strategy but with `robust=False`, so the benchmark
can show what false lights cost when rejection is off.

## 8. Navigation strategies

`run_episode(strategy, seed=42, fog=0.3, false_lights=0,
keeper_rotation=False, max_ticks=400)` runs one crossing. The ship starts
on the left, the harbour is on the right, reefs lie between, and an unknown
current drifts the ship off its intended track — dead reckoning alone
accumulates error. Three strategies are defined:

- **`direct`** — steer a straight line to the harbour, ignoring beacons.
  The unknown current pushes the ship sideways; in fog or even in clear
  air, drift can carry it onto a reef. This is the no-guidance baseline.
- **`lighthouse`** — dead-reckon between periodic triangulated fixes
  (robust mode, Section 6.2), steer via safe waypoint(s) around reefs
  rather than a straight line through them, and slow down or wait when no
  fix is available in thick fog instead of pressing on blind. Waiting
  trades ticks for safety: beams sweep back into alignment and handovers
  end (Section 4), so patience is often rewarded with a fix.
- **`lighthouse_naive`** — identical to `lighthouse` except triangulation
  uses `robust=False`. It isolates the value of robust rejection under
  false lights (Section 7).

An episode ends when the ship reaches the harbour (`arrived`), enters a
reef (`wrecked`), or exhausts `max_ticks` (neither). The result records:
`strategy`, `seed`, `fog`, `arrived`, `wrecked`, `ticks`, `path_length`,
`fixes` (number of triangulated fixes taken), `mean_fix_error` (mean
distance between fix estimates and true position at fix time), and
`false_light_fixes` (fixes that accepted a spoofed identity or whose error
exceeded the implementation's documented threshold; the implementation's
docstring defines this precisely and MUST keep the definition consistent
across strategies, or the comparison is meaningless).

Expected qualitative behaviour — which the benchmark (Section 10) must
confirm with computed numbers, not assert — is that `direct` wrecks more
than `lighthouse` in fog, that dense fog degrades everyone, that keeper
rotation costs time and some arrivals, and that false lights hurt
`lighthouse_naive` far more than `lighthouse`. Where the numbers disagree
with these expectations, the numbers win and the disagreement is reported
(Section 10.2).

## 9. Safety requirements

These requirements bind any consumer of observations or fixes, in the
simulation and in anything modelled on it:

1. A ship MUST NOT navigate on a single bearing. One bearing is a line, not
   a position, and a false light controls that line.
2. A fix MUST require at least two usable bearings from distinct charted
   identities; with fewer, triangulation returns `None` and the ship MUST
   treat its position as unknown, not as "wherever dead reckoning says".
3. When three or more observations are available, robust estimation
   (Section 6.2) SHOULD be used, and the identities used SHOULD be
   recorded so accepted spoofed identities are auditable after the fact.
4. When no fix is available in thick fog, the ship SHOULD slow or wait
   rather than maintain speed on stale dead reckoning near hazards.
5. Steering MUST keep a margin from charted reefs that accounts for fix
   error; a route that is safe only if the fix is exact is not safe.
6. A fix MUST NOT be treated as exact. Bearing noise (Section 5) and
   geometry (Section 6.1) bound its accuracy, and mean fix error is a
   reported quantity precisely so this is not forgotten.
7. The chart is a trust root. If the chart itself is wrong — a beacon
   moved, a position mis-surveyed — every fix is wrong in the same way and
   no amount of robust estimation detects it. Chart integrity is out of
   scope and MUST NOT be silently assumed away in any real-world analogy.

## 10. Benchmark

### 10.1. Scenarios

`benchmark(seeds=range(20))` runs every strategy under every scenario over
the given seeds and aggregates the results. Scenarios:

| Scenario          | Fog  | Keeper rotation | False lights |
|-------------------|------|-----------------|--------------|
| `clear`           | 0.05 | off             | 0            |
| `foggy`           | 0.45 | off             | 0            |
| `dense_fog`       | 0.85 | off             | 0            |
| `keeper_rotation` | 0.45 | on              | 0            |
| `false_lights`    | 0.45 | off             | 2            |

For each scenario and strategy the aggregate reports `arrival_rate`,
`wreck_rate`, `mean_ticks` (over arrived episodes only, else `None`),
`mean_path_length`, and `mean_fix_error`. Rates are fractions of episodes
run. `mean_ticks` is conditioned on arrival because averaging ticks over
wrecks and timeouts would reward failing fast; consumers MUST present it
alongside arrival rate, never alone.

### 10.2. Honest reporting

Benchmark numbers MUST be computed by running episodes. They MUST NOT be
hand-written, interpolated, or adjusted to match expectations. Losses are
part of the result: if `direct` beats `lighthouse` somewhere (for example,
clear air, where guidance costs path length and ticks for safety the ship
did not need), that is reported as-is. If a scenario shows the robust
strategy failing — dense fog starving it of fixes, or false lights
defeating rejection — that is reported as-is. Changing model parameters to
make a strategy look better is permitted only as an explicit, recorded
modelling decision, never silently, and never by weakening a test that
caught the disagreement.

## 11. Command-line interface

The CLI is `bin/lighthouse`, runnable from the repository root as
`./bin/lighthouse` (and equivalently via `python3 bin/lighthouse`). It has
two subcommands:

- `bin/lighthouse demo` — runs a few episodes across the strategies under
  fog with false lights and keeper rotation, and prints each outcome in
  words: whether the ship arrived, wrecked, or did not arrive, in how many
  ticks, with how many fixes and what mean fix error. Exit code 0.
- `bin/lighthouse bench` — runs `lighthouse.sim.benchmark()`, writes the
  full result as JSON to `bench/results.json`, and prints a table of
  scenario × strategy arrival rate, wreck rate, mean ticks, mean path
  length, and mean fix error. Exit code 0. (`bench/benchmark.py` is the
  same benchmark as a standalone script.) `bench/results.json` is a
  generated artifact: it is produced by running the benchmark, never
  hand-edited, and is not committed by the slice that introduces the CLI.

Exit codes:

| Code | Meaning                                                              |
|------|----------------------------------------------------------------------|
| 0    | success (`demo`, `bench`, or `--help`)                               |
| 2    | usage error (no/unknown/extra arguments), or the simulation core (`lighthouse.sim`) is absent |
| 1    | runtime error while running episodes or writing results             |

If the core is absent, `demo` and `bench` MUST refuse with exit code 2 and
a clear message naming the missing core, and MUST NOT fabricate episode or
benchmark results, print placeholder numbers, or write a `results.json`.
Refusing honestly is the specified behaviour for a partial checkout; a
plausible-looking table computed from nothing would violate Section 10.2.

## 12. Security considerations

The threat model is a single class of attacker: false lights spoofing
charted identities from wrong positions (Section 7). The protocol's only
defences are redundancy and consistency (Sections 6.2 and 9). In
particular:

- Observations are unauthenticated. There is no signature, shared secret,
  or challenge-response proving a light is the beacon it claims to be.
  Robust triangulation detects *inconsistency*, not *forgery*; an attacker
  who can place enough false lights, or place one consistently, wins.
- Keeper handover and beam sweep create predictable blind intervals. An
  attacker who knows the schedule knows when genuine beacons are dark or
  misaligned and a false light faces no competition. Staggering phases
  (Sections 4.1 and 4.2) mitigates but does not eliminate this.
- Fog is an attack multiplier: by thinning genuine observations, it pushes
  the ship toward two-bearing fixes where rejection is impossible
  (Section 6.2). The `false_lights` benchmark scenario runs in fog for
  exactly this reason.
- The chart is trusted absolutely (Section 9, item 7). Chart poisoning is
  out of scope and undefended.
- Denial of service — simply darkening or drowning out genuine beacons —
  degrades the ship to waiting or dead reckoning. The protocol prefers
  delay over wreck (Section 8), which is a safety choice, not an
  availability guarantee.

## 13. Honest limits

- **It is a model, not navigation.** Fog, currents, beams, and ships are
  invented parameters in a rectangle. No number produced here says anything
  about real lighthouses, real ships, or real networks.
- **The fog and noise curves are chosen, not measured.** Different
  attenuation or noise parameters would change every benchmark number.
  Comparisons between strategies under identical conditions are the
  meaningful output; absolute rates are artefacts of the parameters.
- **Robust rejection is narrow.** It handles one inconsistent bearing among
  three or more (Section 6.2). It does not handle colluding false lights,
  consistent spoofs, a poisoned chart, or two-bearing fixes.
- **Geometry can defeat accuracy without any attacker.** Collinear or
  clustered beacons make fixes ill-conditioned (Section 6.1); the chart
  layout is part of the protocol's safety, not decoration.
- **Waiting is not always safe or possible.** The strategy slows or waits
  without a fix, but `max_ticks` eventually ends the episode: in dense fog
  the honest outcome may be "did not arrive", and the benchmark reports it
  rather than forcing a result.
- **Determinism is a laboratory property.** Seeded episodes make
  comparisons fair and bugs reproducible; the real world does not rerun
  with the same seed.
- **No authentication exists.** Section 12 is not a list of solved
  problems. Anyone citing this protocol as a security mechanism has
  misread it.

## 14. IANA considerations

None. This document requests no registries, code points, or assignments,
and — per Section 1.1 — could not obtain any if it did.

## 15. References

- `CONTRACT.md` in this repository — the binding build contract for the
  simulation, this specification, the CLI, and the demo.
- RFC 2119 / RFC 8174 — meaning of the requirements keywords only
  (Section 1.3). This document is not an IETF publication.
