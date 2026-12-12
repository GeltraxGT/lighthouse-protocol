"use strict";
/* Lighthouse Protocol — in-browser simulation.
   Mirrors the protocol rules qualitatively (sweeping beams, fog attenuation,
   dead-reckoning drift, waypoint steering, false-light spoofing with robust
   rejection). Not byte-identical to the Python model; not for navigation. */

var W = 960, H = 540;
var HARBOUR = { x: 918, y: 270, r: 46 };
var BEACONS = [
  { id: "A", x: 235, y: 105, period: 9,  phase: 0.0, range: 430 },
  { id: "B", x: 500, y: 445, period: 12, phase: 2.1, range: 450 },
  { id: "C", x: 745, y: 110, period: 10, phase: 4.0, range: 430 }
];
/* False light spoofs Beacon B (the southern beacon) from north of Reef 3:
   a ship that trusts it believes it is far south, and steers north onto the reef. */
var FALSE_LIGHT = { id: "B", x: 628, y: 168, period: 10, phase: 1.2, range: 400,
                    charted: { x: 500, y: 445 } };
var REEFS = [
  { id: 1, x: 345, y: 250, r: 43 },
  { id: 2, x: 548, y: 352, r: 41 },
  { id: 3, x: 702, y: 205, r: 39 }
];

var canvas, ctx;
var state = {
  strategy: "lighthouse",
  falseLight: false,
  fog: 0.45,
  paused: false,
  reducedMotion: false,
  t: 0,
  ships: [],
  nextShipId: 1,
  launchTimer: 0,
  counts: { arrived: 0, wrecked: 0 },
  byStrategy: {
    direct: { arrived: 0, wrecked: 0 },
    lighthouse: { arrived: 0, wrecked: 0 }
  }
};

function $(id) { return document.getElementById(id); }
function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
function dist(ax, ay, bx, by) { var dx = ax - bx, dy = ay - by; return Math.sqrt(dx * dx + dy * dy); }
function angDiff(a, b) {
  var d = (a - b) % (Math.PI * 2);
  if (d > Math.PI) d -= Math.PI * 2;
  if (d < -Math.PI) d += Math.PI * 2;
  return d;
}
function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }

function setStatus(text) { $("status").textContent = "Status: " + text; }

function renderCounters() {
  var atSea = state.ships.filter(function (s) { return s.state === "sailing"; }).length;
  $("counters").textContent =
    "Arrived: " + plural(state.counts.arrived, "ship") +
    " · Wrecked: " + plural(state.counts.wrecked, "ship") +
    " · At sea: " + plural(atSea, "ship");
  $("breakdown").textContent =
    "Direct — arrived " + state.byStrategy.direct.arrived +
    ", wrecked " + state.byStrategy.direct.wrecked +
    ". Lighthouse — arrived " + state.byStrategy.lighthouse.arrived +
    ", wrecked " + state.byStrategy.lighthouse.wrecked + ".";
}

function fogWord(f) {
  if (f < 0.15) return "clear";
  if (f < 0.4) return "light fog";
  if (f < 0.65) return "foggy";
  if (f < 0.85) return "thick fog";
  return "dense fog";
}

/* Unseen current: pushes true position, never the believed one. */
function currentAt(x, y, t) {
  return {
    x: 1.1 * Math.sin(y / 90 + t * 0.05),
    y: 1.9 + 1.2 * Math.sin(x / 150)
  };
}

function launchShip() {
  var sailing = state.ships.filter(function (s) { return s.state === "sailing"; }).length;
  if (sailing >= 6) { setStatus("the channel is full — six ships already at sea."); return; }
  var y = 105 + Math.random() * 330;
  var ship = {
    id: state.nextShipId++,
    strategy: state.strategy,
    x: 42, y: y, bx: 42, by: y, /* true and believed position */
    heading: 0, speed: 46 + Math.random() * 8,
    state: "sailing", age: 0, lastFixAt: -99, fixCooldown: {}, waypoint: null,
    trail: [], flash: 0
  };
  state.ships.push(ship);
  setStatus("ship " + ship.id + " launched using " +
    (ship.strategy === "direct" ? "direct steering (no fixes, straight for the harbour)."
                                : "lighthouse navigation (fixes when a beam sweeps it)."));
  renderCounters();
}

/* Safe waypoint: if a charted reef blocks the believed line to the harbour,
   aim beside it on the side the ship already favours. */
function steeringTarget(ship) {
  if (ship.strategy === "direct") return HARBOUR;
  if (ship.waypoint) {
    var wp = ship.waypoint;
    if (dist(ship.bx, ship.by, wp.x, wp.y) < 38 || ship.bx > wp.reefX + 24) {
      ship.waypoint = null;
    } else {
      return wp;
    }
  }
  for (var i = 0; i < REEFS.length; i++) {
    var reef = REEFS[i];
    var dx = HARBOUR.x - ship.bx, dy = HARBOUR.y - ship.by;
    var len2 = dx * dx + dy * dy;
    var u = ((reef.x - ship.bx) * dx + (reef.y - ship.by) * dy) / len2;
    if (u < 0.02 || u > 1 || ship.bx > reef.x - 15) continue; /* reef abeam/behind: passed */
    var px = ship.bx + u * dx, py = ship.by + u * dy;
    var clearance = reef.r + 44;
    if (dist(px, py, reef.x, reef.y) < clearance &&
        dist(ship.bx, ship.by, reef.x, reef.y) > reef.r + 12) {
      var side = ship.by <= reef.y ? -1 : 1;
      /* Prefer the side with more open water. */
      if (reef.y + side * clearance > H - 40 || reef.y + side * clearance < 40) side = -side;
      ship.waypoint = { x: reef.x, reefX: reef.x,
                        y: clamp(reef.y + side * clearance, 36, H - 36) };
      return ship.waypoint;
    }
  }
  return HARBOUR;
}

function beamAngle(beacon, t) { return (t / beacon.period) * Math.PI * 2 + beacon.phase; }

/* A fix happens only while the beam points at the ship and fog-attenuated
   range still reaches it. Bearing noise grows with fog. */
function tryFixes(ship) {
  if (ship.strategy !== "lighthouse") return;
  var sources = BEACONS.map(function (b) { return { beacon: b, falseLight: false }; });
  if (state.falseLight) sources.push({ beacon: FALSE_LIGHT, falseLight: true });
  sources.forEach(function (src) {
    var b = src.beacon;
    var key = (src.falseLight ? "false" : b.id);
    if (state.t - (ship.fixCooldown[key] || -99) < 1.2) return;
    var d = dist(ship.x, ship.y, b.x, b.y);
    var reach = b.range * (1 - 0.68 * state.fog);
    if (d > reach) return;
    var toShip = Math.atan2(ship.y - b.y, ship.x - b.x);
    if (Math.abs(angDiff(beamAngle(b, state.t), toShip)) > 0.055) return;
    ship.fixCooldown[key] = state.t;
    ship.flash = 0.6;

    if (src.falseLight) {
      /* Robust rejection: a recent true fix makes the spoof inconsistent. */
      if (state.t - ship.lastFixAt < 2.5) {
        setStatus("ship " + ship.id + " rejected a false-light fix claiming to be " +
          "Beacon " + b.id + " — it disagreed with a recent true fix.");
        return;
      }
      var sx = b.charted.x - b.x, sy = b.charted.y - b.y;
      var sl = Math.sqrt(sx * sx + sy * sy) || 1;
      ship.bx += (sx / sl) * 115;
      ship.by += (sy / sl) * 115;
      ship.waypoint = null;
      setStatus("ship " + ship.id + " accepted a false-light fix claiming to be " +
        "Beacon " + b.id + " — its believed position is now wrong, steering it toward danger.");
      return;
    }
    var noise = 2 + state.fog * 16;
    ship.bx = ship.x + (Math.random() * 2 - 1) * noise;
    ship.by = ship.y + (Math.random() * 2 - 1) * noise;
    ship.lastFixAt = state.t;
    setStatus("ship " + ship.id + " got a fix from Beacon " + b.id +
      " as its beam swept past — believed position corrected" +
      (state.fog > 0.65 ? " (noisily, in dense fog)." : "."));
  });
}

function step(dt) {
  state.t += dt;
  state.launchTimer -= dt;
  var sailing = state.ships.filter(function (s) { return s.state === "sailing"; }).length;
  if (state.launchTimer <= 0 && sailing < 5) { launchShip(); state.launchTimer = 3.6; }

  state.ships.forEach(function (ship) {
    if (ship.state !== "sailing") { ship.flash = Math.max(0, ship.flash - dt); return; }
    ship.age += dt;
    tryFixes(ship);
    var target = steeringTarget(ship);
    ship.heading = Math.atan2(target.y - ship.by, target.x - ship.bx);
    /* Lighthouse ships slow down when they have had no fix for a while in fog. */
    var speed = ship.speed;
    if (ship.strategy === "lighthouse" && state.t - ship.lastFixAt > 7 && state.fog > 0.6) {
      speed *= 0.45;
    }
    var vx = Math.cos(ship.heading) * speed;
    var vy = Math.sin(ship.heading) * speed;
    var cur = currentAt(ship.x, ship.y, state.t);
    ship.bx += vx * dt; ship.by += vy * dt;             /* believed: no current */
    ship.x += (vx + cur.x) * dt; ship.y += (vy + cur.y) * dt; /* true: drifted */
    ship.x = clamp(ship.x, 14, W - 10);
    ship.y = clamp(ship.y, 16, H - 16);
    ship.flash = Math.max(0, ship.flash - dt);
    if (ship.trail.length === 0 ||
        dist(ship.x, ship.y, ship.trail[ship.trail.length - 1].x,
             ship.trail[ship.trail.length - 1].y) > 14) {
      ship.trail.push({ x: ship.x, y: ship.y });
      if (ship.trail.length > 90) ship.trail.shift();
    }

    for (var i = 0; i < REEFS.length; i++) {
      if (dist(ship.x, ship.y, REEFS[i].x, REEFS[i].y) < REEFS[i].r - 4) {
        ship.state = "wrecked";
        state.counts.wrecked++;
        state.byStrategy[ship.strategy].wrecked++;
        setStatus("ship " + ship.id + " (" + ship.strategy + ") wrecked on Reef " +
          REEFS[i].id + ". Its believed position was " +
          Math.round(dist(ship.x, ship.y, ship.bx, ship.by)) + " pixels from the truth.");
        renderCounters();
        return;
      }
    }
    if (dist(ship.x, ship.y, HARBOUR.x, HARBOUR.y) < HARBOUR.r) {
      ship.state = "arrived";
      state.counts.arrived++;
      state.byStrategy[ship.strategy].arrived++;
      setStatus("ship " + ship.id + " (" + ship.strategy + ") arrived at the harbour safely.");
      renderCounters();
    } else if (ship.age > 110) {
      ship.state = "lost";
      setStatus("ship " + ship.id + " (" + ship.strategy + ") is overdue and presumed lost in the fog.");
      renderCounters();
    }
  });
  /* Keep finished hulls briefly as markers, then clear them. */
  state.ships = state.ships.filter(function (s) {
    return s.state === "sailing" || (s.doneAge = (s.doneAge || 0) + dt) < 7;
  });
}

/* ---------- drawing ---------- */

function drawSea() {
  var g = ctx.createLinearGradient(0, 0, W, H);
  g.addColorStop(0, "#0c2742");
  g.addColorStop(0.55, "#0a1e33");
  g.addColorStop(1, "#071627");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = "rgba(140,190,220,0.10)";
  ctx.lineWidth = 1.4;
  for (var row = 0; row < 9; row++) {
    ctx.beginPath();
    for (var x = 0; x <= W; x += 16) {
      var y = 34 + row * 60 + Math.sin(x / 70 + row * 1.7 +
        (state.reducedMotion ? 0 : state.t * 0.35)) * 5;
      if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
}

function drawReef(reef) {
  ctx.save();
  ctx.translate(reef.x, reef.y);
  /* foam ring */
  ctx.strokeStyle = "rgba(220,240,245,0.5)";
  ctx.lineWidth = 2;
  ctx.setLineDash([7, 6]);
  ctx.beginPath(); ctx.arc(0, 0, reef.r + 7, 0, Math.PI * 2); ctx.stroke();
  ctx.setLineDash([]);
  /* rock body: irregular polygon, deterministic per reef */
  ctx.fillStyle = "#2b2f36";
  ctx.strokeStyle = "#565e68";
  ctx.beginPath();
  for (var i = 0; i <= 11; i++) {
    var a = (i / 11) * Math.PI * 2;
    var rr = reef.r * (0.82 + 0.18 * Math.sin(a * 3 + reef.id * 2.3));
    var x = Math.cos(a) * rr, y = Math.sin(a) * rr * 0.82;
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.closePath(); ctx.fill(); ctx.stroke();
  ctx.fillStyle = "#454c56";
  ctx.beginPath(); ctx.arc(-reef.r * 0.25, -reef.r * 0.2, reef.r * 0.34, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = "#d7e6ee";
  ctx.font = "600 13px Georgia, serif";
  ctx.textAlign = "center";
  ctx.fillText("Reef " + reef.id, 0, 5);
  ctx.restore();
}

function drawHarbour() {
  ctx.save();
  ctx.translate(HARBOUR.x, HARBOUR.y);
  ctx.fillStyle = "#17344e";
  ctx.fillRect(6, -110, 60, 220);
  ctx.strokeStyle = "#7fd1c0"; ctx.lineWidth = 2;
  ctx.strokeRect(6, -110, 60, 220);
  ctx.fillStyle = "#ffcf87";
  [-80, -40, 0, 40, 80].forEach(function (y) {
    ctx.beginPath(); ctx.arc(18, y, 4, 0, Math.PI * 2); ctx.fill();
  });
  ctx.fillStyle = "#e8eef4";
  ctx.font = "600 14px Georgia, serif";
  ctx.textAlign = "center";
  ctx.save(); ctx.rotate(Math.PI / 2); ctx.fillText("HARBOUR", 0, -28); ctx.restore();
  /* safe-water ring */
  ctx.strokeStyle = "rgba(127,209,192,0.55)";
  ctx.setLineDash([5, 6]);
  ctx.beginPath(); ctx.arc(0, 0, HARBOUR.r, 0, Math.PI * 2); ctx.stroke();
  ctx.restore();
}

function drawBeam(beacon, warm) {
  var angle = beamAngle(beacon, state.t);
  var reach = beacon.range * (1 - 0.68 * state.fog);
  var spread = 0.085;
  var g = ctx.createRadialGradient(beacon.x, beacon.y, 8, beacon.x, beacon.y, reach);
  g.addColorStop(0, warm ? "rgba(255,207,135,0.55)" : "rgba(255,140,110,0.5)");
  g.addColorStop(1, "rgba(255,207,135,0)");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.moveTo(beacon.x, beacon.y);
  ctx.arc(beacon.x, beacon.y, reach, angle - spread, angle + spread);
  ctx.closePath(); ctx.fill();
}

function drawBeacon(beacon, isFalse) {
  drawBeam(beacon, !isFalse);
  ctx.save();
  ctx.translate(beacon.x, beacon.y);
  /* tower */
  ctx.fillStyle = isFalse ? "#4a2c26" : "#e8e2d4";
  ctx.beginPath();
  ctx.moveTo(-8, 16); ctx.lineTo(-5, -14); ctx.lineTo(5, -14); ctx.lineTo(8, 16);
  ctx.closePath(); ctx.fill();
  ctx.fillStyle = isFalse ? "#ff9d8a" : "#b3402f";
  ctx.fillRect(-6.5, -4, 13, 6);
  ctx.fillRect(-7.5, 8, 15, 5);
  /* lamp */
  ctx.fillStyle = isFalse ? "#ff8a70" : "#ffd98f";
  ctx.beginPath(); ctx.arc(0, -18, 6, 0, Math.PI * 2); ctx.fill();
  ctx.strokeStyle = "rgba(255,217,143,0.8)";
  ctx.beginPath(); ctx.arc(0, -18, 10, 0, Math.PI * 2); ctx.stroke();
  if (isFalse) {
    ctx.strokeStyle = "#ff9d8a"; ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(-11, -30); ctx.lineTo(11, -8);
    ctx.moveTo(11, -30); ctx.lineTo(-11, -8);
    ctx.stroke();
  }
  ctx.fillStyle = isFalse ? "#ffb3a3" : "#f2e9d5";
  ctx.font = "600 13px Georgia, serif";
  ctx.textAlign = "center";
  ctx.fillText(isFalse ? "FALSE LIGHT (claims B)" : "Beacon " + beacon.id, 0, 34);
  ctx.restore();
}

function drawShip(ship) {
  /* wake trail */
  ctx.strokeStyle = ship.state === "wrecked" ? "rgba(255,157,138,0.5)"
                                               : "rgba(190,225,240,0.35)";
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ship.trail.forEach(function (p, i) {
    if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
  });
  ctx.stroke();

  /* believed position: dashed cross + link, for lighthouse ships */
  if (ship.strategy === "lighthouse" && ship.state === "sailing") {
    ctx.strokeStyle = "rgba(255,207,135,0.75)";
    ctx.setLineDash([4, 5]);
    ctx.beginPath(); ctx.moveTo(ship.x, ship.y); ctx.lineTo(ship.bx, ship.by); ctx.stroke();
    ctx.setLineDash([]);
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(ship.bx - 7, ship.by - 7); ctx.lineTo(ship.bx + 7, ship.by + 7);
    ctx.moveTo(ship.bx + 7, ship.by - 7); ctx.lineTo(ship.bx - 7, ship.by + 7);
    ctx.stroke();
  }

  ctx.save();
  ctx.translate(ship.x, ship.y);
  ctx.rotate(ship.heading);
  if (ship.flash > 0) {
    ctx.strokeStyle = "rgba(255,217,143," + (ship.flash / 0.6 * 0.9) + ")";
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(0, 0, 20 + (0.6 - ship.flash) * 26, 0, Math.PI * 2); ctx.stroke();
  }
  ctx.fillStyle = ship.state === "wrecked" ? "#8a4a3d"
                : ship.state === "arrived" ? "#3f7d6b" : "#e9eef2";
  ctx.strokeStyle = "#10222f"; ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(15, 0); ctx.lineTo(-10, -7); ctx.lineTo(-6, 0); ctx.lineTo(-10, 7);
  ctx.closePath(); ctx.fill(); ctx.stroke();
  ctx.fillStyle = ship.strategy === "direct" ? "#b3402f" : "#1f6f5f";
  ctx.fillRect(-4, -3, 7, 6);
  ctx.restore();

  ctx.fillStyle = "#d7e6ee";
  ctx.font = "12px Georgia, serif";
  ctx.textAlign = "center";
  var label = "Ship " + ship.id + " (" + ship.strategy + ")" +
    (ship.state === "wrecked" ? " — wrecked" :
     ship.state === "arrived" ? " — arrived" :
     ship.state === "lost" ? " — lost" : "");
  ctx.fillText(label, ship.x, ship.y - 16);
}

function drawFog() {
  if (state.fog <= 0.02) return;
  var g = ctx.createLinearGradient(0, 0, W, H);
  g.addColorStop(0, "rgba(196,212,224," + (0.10 + state.fog * 0.34) + ")");
  g.addColorStop(0.5, "rgba(176,196,212," + (0.05 + state.fog * 0.22) + ")");
  g.addColorStop(1, "rgba(196,212,224," + (0.10 + state.fog * 0.36) + ")");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  /* drifting fog banks (static under prefers-reduced-motion) */
  for (var i = 0; i < 7; i++) {
    var drift = state.reducedMotion ? 0 : (state.t * (6 + i * 2)) % (W + 420);
    var x = ((i * 173 + drift) % (W + 420)) - 210;
    var y = 60 + (i * 71) % (H - 110);
    var r = 150 + (i % 3) * 70;
    var rg = ctx.createRadialGradient(x, y, 10, x, y, r);
    rg.addColorStop(0, "rgba(210,224,234," + state.fog * 0.30 + ")");
    rg.addColorStop(1, "rgba(210,224,234,0)");
    ctx.fillStyle = rg;
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
  }
}

function draw() {
  drawSea();
  REEFS.forEach(drawReef);
  drawHarbour();
  BEACONS.forEach(function (b) { drawBeacon(b, false); });
  if (state.falseLight) drawBeacon(FALSE_LIGHT, true);
  state.ships.forEach(drawShip);
  drawFog();
  /* compass note, in words not colour alone */
  ctx.fillStyle = "rgba(232,238,244,0.85)";
  ctx.font = "12px Georgia, serif";
  ctx.textAlign = "left";
  ctx.fillText("Ships sail left → harbour. Fog: " + Math.round(state.fog * 100) +
    "% (" + fogWord(state.fog) + "). Strategy for new ships: " + state.strategy +
    ". False light: " + (state.falseLight ? "on" : "off") + ".", 14, H - 14);
}

/* ---------- controls ---------- */

function setStrategy(strategy) {
  state.strategy = strategy;
  $("btn-direct").setAttribute("aria-pressed", String(strategy === "direct"));
  $("btn-lighthouse").setAttribute("aria-pressed", String(strategy === "lighthouse"));
  setStatus("new ships will use " + strategy + " navigation.");
}
function setFalseLight(on) {
  state.falseLight = on;
  var btn = $("btn-false");
  btn.setAttribute("aria-pressed", String(on));
  btn.textContent = "False light: " + (on ? "on" : "off");
  setStatus(on ? "a false light now spoofs Beacon B from north of Reef 3."
               : "the false light is extinguished; only true beacons shine.");
}
function setPaused(paused) {
  state.paused = paused;
  var btn = $("btn-pause");
  btn.setAttribute("aria-pressed", String(paused));
  btn.textContent = paused ? "Resume" : "Pause";
  setStatus(paused ? "simulation paused." : "simulation running.");
}
function resetCounters() {
  state.counts = { arrived: 0, wrecked: 0 };
  state.byStrategy = { direct: { arrived: 0, wrecked: 0 },
                       lighthouse: { arrived: 0, wrecked: 0 } };
  renderCounters();
  setStatus("counters reset to zero; ships at sea keep sailing.");
}

function init() {
  canvas = $("sea");
  ctx = canvas.getContext("2d");
  state.reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  $("btn-direct").addEventListener("click", function () { setStrategy("direct"); });
  $("btn-lighthouse").addEventListener("click", function () { setStrategy("lighthouse"); });
  $("btn-false").addEventListener("click", function () { setFalseLight(!state.falseLight); });
  $("btn-launch").addEventListener("click", launchShip);
  $("btn-pause").addEventListener("click", function () { setPaused(!state.paused); });
  $("btn-reset").addEventListener("click", resetCounters);
  $("fog").addEventListener("input", function (event) {
    state.fog = Number(event.target.value) / 100;
    $("fog-value").textContent = event.target.value + "% — " + fogWord(state.fog);
  });

  document.addEventListener("keydown", function (event) {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    var tag = (event.target && event.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA") return;
    var key = event.key.toLowerCase();
    if (key === "d") setStrategy("direct");
    else if (key === "l") setStrategy("lighthouse");
    else if (key === "f") setFalseLight(!state.falseLight);
    else if (key === "n") launchShip();
    else if (key === "p") setPaused(!state.paused);
    else if (key === "r") resetCounters();
  });

  renderCounters();
  launchShip();
  state.launchTimer = 2.2;
  if (state.reducedMotion) {
    setPaused(true);
    setStatus("reduced motion is preferred, so the simulation starts paused. " +
      "Press Resume (or P) to run it; fog banks and waves stay still.");
  }
  $("loading").hidden = true;

  var last = null;
  function frame(now) {
    if (last === null) last = now;
    var dt = Math.min((now - last) / 1000, 0.05);
    last = now;
    if (!state.paused) step(dt);
    draw();
    window.requestAnimationFrame(frame);
  }
  window.requestAnimationFrame(frame);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
