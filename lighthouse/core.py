"""Core model for the Lighthouse Protocol simulation.

Beacons sweep a beam, keepers rotate (handover darkness), fog attenuates
signal strength and bearing accuracy, and ships triangulate their position
from bearings to charted beacons. False lights spoof a charted beacon's id
from a wrong position.

This is a simulation model, not a navigation system.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

# Beam half-width in radians: a ship can only observe a beacon while the
# sweeping beam points roughly at it.
BEAM_HALF_WIDTH = 1.2
# Minimum attenuated strength for an observation to register at all.
STRENGTH_THRESHOLD = 0.03
# Ticks a beacon stays dark during keeper handover.
HANDOVER_TICKS = 2


@dataclass
class Beacon:
    """A lighthouse beacon. ``phase`` is the beam angle (radians) at tick 0.

    If ``keeper_period`` > 0 the keeper rotates: the beacon is dark for
    ``HANDOVER_TICKS`` ticks every ``keeper_period`` ticks, offset by phase
    so beacons with different phases hand over at different times.
    A false light (``false_light=True``) physically sits at (x, y) but
    reports ``spoof_id`` -- the id of a charted beacon elsewhere.
    """

    id: str
    x: float
    y: float
    range: float = 60.0
    period: int = 12
    phase: float = 0.0
    keeper_period: int = 0
    false_light: bool = False
    spoof_id: str | None = None

    def beam_angle(self, tick: int) -> float:
        """Beam direction (radians, in [0, 2*pi)) at ``tick``."""
        if self.period <= 0:
            return self.phase % (2 * math.pi)
        return (self.phase + 2 * math.pi * (tick % self.period) / self.period) % (
            2 * math.pi
        )

    def is_lit(self, tick: int) -> bool:
        """False during keeper handover darkness, True otherwise."""
        if self.keeper_period <= 0:
            return True
        offset = int((self.phase % (2 * math.pi)) / (2 * math.pi) * self.keeper_period)
        return ((tick + offset) % self.keeper_period) >= HANDOVER_TICKS


@dataclass
class Reef:
    x: float
    y: float
    r: float

    def contains(self, x: float, y: float) -> bool:
        return (x - self.x) ** 2 + (y - self.y) ** 2 <= self.r**2


@dataclass
class Observation:
    """One bearing sighting. ``bearing`` is the direction from the beacon
    toward the ship (radians). For a false light, ``beacon_id`` is the
    spoofed charted id, so the ship cannot tell it apart by id alone."""

    beacon_id: str
    bearing: float
    distance_est: float
    strength: float
    tick: int


@dataclass
class World:
    beacons: list[Beacon]
    reefs: list[Reef]
    fog: float = 0.3
    width: float = 200.0
    height: float = 120.0

    def charted(self) -> dict[str, tuple[float, float]]:
        """id -> (x, y) for genuine (non-false) beacons: the ship's chart."""
        return {b.id: (b.x, b.y) for b in self.beacons if not b.false_light}

    def observe(self, x: float, y: float, tick: int, rng: random.Random) -> list[Observation]:
        """Observations available to a ship at (x, y) on ``tick``.

        A beacon contributes only if it is lit (no keeper handover), its
        beam points at the ship (within BEAM_HALF_WIDTH), and its
        fog-attenuated strength passes STRENGTH_THRESHOLD. Fog shrinks the
        effective range and increases bearing noise as strength falls.
        """
        fog = min(max(self.fog, 0.0), 1.0)
        out: list[Observation] = []
        for b in self.beacons:
            if not b.is_lit(tick):
                continue
            dx, dy = x - b.x, y - b.y
            dist = math.hypot(dx, dy)
            eff_range = b.range * (1.0 - 0.55 * fog)
            if dist > eff_range or dist == 0:
                continue
            bearing_true = math.atan2(dy, dx)
            diff = _angle_diff(b.beam_angle(tick), bearing_true)
            if abs(diff) > BEAM_HALF_WIDTH:
                continue
            alignment = math.cos(diff / BEAM_HALF_WIDTH * math.pi / 2)
            strength = (1.0 - dist / eff_range) * (0.35 + 0.65 * alignment)
            if strength < STRENGTH_THRESHOLD:
                continue
            sigma = 0.002 + 0.03 * fog * (1.3 - strength)
            bearing = bearing_true + rng.gauss(0.0, sigma)
            distance_est = dist * (1.0 + rng.gauss(0.0, 0.02 + 0.10 * fog))
            out.append(
                Observation(
                    beacon_id=b.spoof_id if (b.false_light and b.spoof_id) else b.id,
                    bearing=bearing,
                    distance_est=max(distance_est, 0.0),
                    strength=strength,
                    tick=tick,
                )
            )
        return out


def _angle_diff(a: float, b: float) -> float:
    """Smallest signed difference a - b, wrapped to [-pi, pi]."""
    return (a - b + math.pi) % (2 * math.pi) - math.pi


def _solve_bearings(
    obs: list[Observation], charted: dict[str, tuple[float, float]]
) -> tuple[float, float, float] | None:
    """Least-squares intersection of bearing rays.

    Returns (x, y, rms_residual) or None if the geometry is degenerate
    (e.g. near-parallel bearings). Residual is the RMS perpendicular
    distance from the solution to each bearing ray, in world units.
    """
    # Minimise sum |(I - u u^T)(p - b)|^2  ->  A p = c
    a00 = a01 = a11 = c0 = c1 = 0.0
    rays = []
    for o in obs:
        bx, by = charted[o.beacon_id]
        ux, uy = math.cos(o.bearing), math.sin(o.bearing)
        rays.append((bx, by, ux, uy))
        m00, m01, m11 = 1 - ux * ux, -ux * uy, 1 - uy * uy
        a00 += m00
        a01 += m01
        a11 += m11
        c0 += m00 * bx + m01 * by
        c1 += m01 * bx + m11 * by
    det = a00 * a11 - a01 * a01
    if abs(det) < 1e-9:
        return None
    px = (c0 * a11 - c1 * a01) / det
    py = (a00 * c1 - a01 * c0) / det
    sq = 0.0
    for bx, by, ux, uy in rays:
        # Perpendicular distance from p to the ray line through b.
        sq += ((px - bx) * uy - (py - by) * ux) ** 2
    return px, py, math.sqrt(sq / len(rays))


def triangulate(
    observations: list[Observation],
    charted: dict[str, tuple[float, float]],
    robust: bool = True,
) -> tuple[float, float, list[str]] | None:
    """Estimate position from bearing observations against the chart.

    Returns ``(x, y, used_ids)`` or None if fewer than 2 usable bearings
    (unknown ids are ignored) or the geometry is degenerate.

    Robust mode (default): with >= 4 observations, also try every
    leave-one-out subset and accept the best subset only if its residual
    is less than half the full-set residual -- a strong sign one bearing
    (e.g. a false light spoofing a charted id from the wrong place) is
    inconsistent with the rest. Limits, honestly: robust mode can reject
    at most one bad bearing; it needs >= 4 bearings because any 2 rays
    intersect exactly (zero residual), so with 2-3 observations a false
    light cannot be identified this way; and a false light whose bearing
    happens to agree with the genuine rays will not be detected. Never
    trust a single bearing.
    """
    usable = [o for o in observations if o.beacon_id in charted]
    if len(usable) < 2:
        return None
    full = _solve_bearings(usable, charted)
    if full is None:
        return None
    best_obs, best = usable, full
    if robust and len(usable) >= 4:
        for i in range(len(usable)):
            subset = usable[:i] + usable[i + 1 :]
            solved = _solve_bearings(subset, charted)
            if solved is not None and solved[2] < best[2]:
                best_obs, best = subset, solved
        # Only drop a bearing on strong evidence; otherwise keep all.
        if best is not full and best[2] >= 0.5 * full[2]:
            best_obs, best = usable, full
    return best[0], best[1], [o.beacon_id for o in best_obs]
