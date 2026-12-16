  // ---- Soft body: 28 points on a spring ring, as Goo.swift does (Goo.count = 28) ----
  // The body is not a fixed ellipse with a separate skirt under it. It is a closed ring of points
  // that each spring toward their place on the outline, are pushed apart from their neighbours, and
  // are then held in by the skin (never further than 0.62R from that place), by the floor, and by
  // whatever edge it is hanging on. Everything else — the strands, the squash, the wobble after a
  // drag — falls out of that ring instead of being animated on top of it.
  var GOO_N = 28;
  var ring = [], ringV = [];
  var bodyV = { x: 0, y: 0 };

  // Held on a window's edge. `landed(true)` in, `landed(false)` out. While held the body sinks and
  // spreads onto the glass and three short toes press the frame; the edge is where the window is, so
  // `attachDir` says which side of this canvas that edge falls on (+1 right, -1 left).
  var attached = false;
  var attachMix = 0;            // 0 = free on the desktop, 1 = fully pressed on an edge
  var attachDir = 1;            // which side the held window lies on, in canvas space
  var edgeX = -9999;            // where the edge is in canvas space; the window sits to the left of us

  for (var gi = 0; gi < GOO_N; gi++) {
    var ga = gi / GOO_N * Math.PI * 2;
    ring.push({ x: C.x + Math.cos(ga) * R, y: C.y + Math.sin(ga) * R });
    ringV.push({ x: 0, y: 0 });
  }

  // Four short legs under the body (Goo.swift:576 leg(k)): f = k − 1.5, spread 0.32R.
  // ARM_ANGLES holds the four f coefficients k−1.5 (k=0..3), not fan angles.
  var ARM_ANGLES = [-1.5, -0.5, 0.5, 1.5];

  // Reduced motion: no infinite breath, no drifting Z, no spiral spin; only one-shot state transitions play.
  var reduceMotion = false;
  var mq = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  function readMotion() { reduceMotion = !!(mq && mq.matches); }
  readMotion();
  if (mq && typeof mq.addEventListener === "function") mq.addEventListener("change", readMotion);

  // ---- State definitions (aligned with GooDrawing.drawFace / drawBody / drawArms and BRIEF §4) ----
  // eye: open | happy | sleep   pupil: normal | constrict | spiral | none   mouth: see drawMouth
  var STATES = {
    idle:      { eye: "open",  pupil: "normal",    mouth: "smile",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0 },
    glance:    { eye: "open",  pupil: "normal",    mouth: "smile",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0 },
    nibble:    { eye: "open",  pupil: "normal",    mouth: "nibble",     sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0 },
    // Caught: it is pulled up taut rather than simply bigger, the pupils shrink, breath stops almost.
    grabbed:   { eye: "open",  pupil: "constrict", mouth: "smallO",     sx: 0.98, sy: 1.30, cy: -0.06, breathAmp: 0.008, breathSpeed: 1.5, armReach: 0, sway: 0.30, flatten: 0 },
    landing:   { eye: "open",  pupil: "normal",    mouth: "smile",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0 },
    thinking:  { eye: "open",  pupil: "constrict", mouth: "smallSmile", sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.015, breathSpeed: 1.2, armReach: 0, sway: 0.08, flatten: 0 },
    speaking:  { eye: "open",  pupil: "normal",    mouth: "speaking",   sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0 },
    // Reaching for the pointer: the strands have to cover real distance, so armReach is well past 1.
    working:   { eye: "open",  pupil: "normal",    mouth: "press",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.015, breathSpeed: 1.2, armReach: 1.9, sway: 0.08, flatten: 0 },
    happy:     { eye: "happy", pupil: "none",     mouth: "openBig",    sx: 1.06, sy: 1.06, cy: 0,     breathAmp: 0.025, breathSpeed: 1.8, armReach: 0, sway: 0.14, flatten: 0 },
    oops:      { eye: "open",  pupil: "normal",    mouth: "frown",      sx: 0.96, sy: 0.98, cy: 0,     breathAmp: 0.012, breathSpeed: 1.1, armReach: 0, sway: 0.10, flatten: 0 },
    sleeping:  { eye: "sleep", pupil: "none",     mouth: "dot",         sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.040, breathSpeed: 1.1, armReach: 0, sway: 0.04, flatten: 0 },
    // Seeing stars: the body staggers side to side (the sinusoid is in frame), sway turned up to match.
    dizzy:     { eye: "open",  pupil: "spiral",    mouth: "wave",       sx: 1.02, sy: 1.02, cy: 0,     breathAmp: 0.015, breathSpeed: 2.0, armReach: 0, sway: 0.30, flatten: 0 },
    // Given up on the day: spread out rather than merely squashed — wider than the body is tall.
    puddle:    { eye: "open",  pupil: "normal",    mouth: "puddleLine", sx: 1.34, sy: 0.54, cy: 0.16,  breathAmp: 0.008, breathSpeed: 0.9, armReach: 0, sway: 0.04, flatten: 1.6 },
    guilty:    { eye: "open",  pupil: "normal",    mouth: "guilty",     sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.018, breathSpeed: 1.3, armReach: 0, sway: 0.10, flatten: 0 },
    // Thrown at a screen edge: it hits flat and stays spread out, eyes wide, mouth a squiggle.
    splat:     { eye: "open",  pupil: "constrict", mouth: "wave",       sx: 0.54, sy: 1.44, cy: 0.02,  breathAmp: 0.010, breathSpeed: 1.1, armReach: 0, sway: 0.04, flatten: 0.2 },
    // Looking in from past the edge of the screen: the near half only.
    peek:      { eye: "open",  pupil: "normal",    mouth: "smallSmile", sx: 0.94, sy: 1.06, cy: 0.02,  breathAmp: 0.016, breathSpeed: 1.3, armReach: 0, sway: 0.06, flatten: 0 },
    // Poked once too often: ink everywhere, and it runs.
    ink:       { eye: "open",  pupil: "spiral",    mouth: "smallO",     sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 2.4, armReach: 0, sway: 0.18, flatten: 0 },
    // Recording: same body as idle, constricted pupil and a lit red dot (dot: 1).
    recording:        { eye: "open", pupil: "constrict", mouth: "smile", sx: 1, sy: 1, cy: 0, breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 1 },
    // Paused on: the dot is off, the body keeps the idle look; the state name stays so the UI can say "paused".
    recordingPaused:  { eye: "open", pupil: "normal",    mouth: "smile", sx: 1, sy: 1, cy: 0, breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 }
  };

  // Driven not by a mood but by what happened to the body: a fling onto an edge presses it flat
  // against the frame it hit, looking in from outside the screen leaves only part of it on screen,
  // and being poked spits ink. These ease on their own clocks, not the 0.18 s state tau.
  var splat = 0;        // 0..1, flattened against a screen edge
  var peek = 0;         // 0..1, the near half only is inside the screen
  var peekDir = 1;      // +1 hangs off the right edge, -1 off the left
  var inkDrops = [];    // spilt ink: {x, y, vx, vy, r, life, max}

  var current = "idle";
  var TRANSITION = 0.18; // seconds: eye/mouth shapes ease across, no 0.1s hard cut

  // Eased numeric copy of the target state. `dot` is carried alongside: old states have no dot field,
  // so it is defaulted here and eased on its own line in frame() instead of joining the forEach array
  // (a missing field there would ease toward NaN).
  function cloneDef(d) {
    return { sx: d.sx, sy: d.sy, cy: d.cy, breathAmp: d.breathAmp, breathSpeed: d.breathSpeed, armReach: d.armReach, sway: d.sway, flatten: d.flatten, dot: d.dot || 0 };
  }
  var cur = cloneDef(STATES.idle);

  // Crossfade bookkeeping for the two categorical systems (eye kind, mouth kind).
  var eyePrev = "open", eyeFrom = -10;
  var mouthPrev = "smile", mouthFrom = -10;

  function setState(name) {
    if (!STATES[name] || name === current) return;
    eyePrev = STATES[current].eye;
    mouthPrev = STATES[current].mouth;
    var t = frame.last != null ? frame.last : 0;
    eyeFrom = t;
    mouthFrom = t;
    current = name;
    // Entering `landing` plays the same one-shot hop and squash as a landed() call; it does not stack.
    if (name === "landing") {
      bounce.vy = -1.6;
      bounce.vs = -0.16;
    }
  }

  // Per-leg eased joints: each joint springs toward its target, so the limbs trail and settle instead of snapping.
  var legs = ARM_ANGLES.map(function (f, k) {
    var target = legTarget(k, 0, 0, 0, C.x, C.y);
    return { f: f, k: k, target: target, cur: target.map(function (p) { return { x: p.x, y: p.y }; }) };
  });

  // Landing bounce: a small hop and squash that springs back with a touch of overshoot.
  var bounce = { x: 0, y: 0, vx: 0, vy: 0, scale: 1, vs: 0 };

  // Idle breathing and random blinking.
  var breathPhase = Math.random() * Math.PI * 2;
  var blinkStart = -10;
  var nextBlink = 2.5 + Math.random() * 3;

  // Gaze: pupil offset toward the pointer, eased; 0.43 eye radius max (Swift: gaze * lRX * 0.43).
  var gaze = { x: 0, y: 0 };
  var gazeTarget = { x: 0, y: 0 };

  var dragging = false;

  // One leg's resting joints (Goo.swift:576-599): hip, knee, foot. The foot ends in a plain round pad;
  // no curled side tip — that used to read as a free hook on the outside of each outer leg.
  // f = k − 1.5; foot hangs at cy+1.24R, cx±0.476R, only ~0.24R shows below the body.
  function legTarget(k, t, swayAmp, flatten, ox, oy) {
    var f = k - 1.5;
    var side = f > 0 ? 1 : -1;
    var wiggle = reduceMotion ? 0 : Math.sin(t * 9 + k * 1.7) * R * 0.14;
    var sway = side * swayAmp * R * 0.15;
    var hip = { x: ox + f * 0.256 * R, y: oy + 0.62 * R };
    var foot = { x: ox + f * 0.476 * R + wiggle + sway, y: oy + 1.24 * R };
    var knee = { x: (hip.x + foot.x) / 2 + f * 0.08 * R, y: (hip.y + foot.y) / 2 };
    var pts = [hip, knee, foot];
    if (flatten > 0) {
      // Puddle: press the legs flat and splay them out horizontally into the spread instead of hanging down.
      for (var i = 1; i < pts.length; i++) {
        var hx = ox + side * (0.55 * R + i * 0.09 * R);
        var hy = oy + 0.78 * R;
        pts[i].x = pts[i].x * (1 - flatten) + hx * flatten;
        pts[i].y = pts[i].y * (1 - flatten) + hy * flatten;
      }
    }
    return pts;
  }

  function easeJoint(cur, target, k, damping, dt) {
    cur.vx = (cur.vx || 0) + ((target.x - cur.x) * k - (cur.vx || 0) * damping) * dt;
    cur.vy = (cur.vy || 0) + ((target.y - cur.y) * k - (cur.vy || 0) * damping) * dt;
    cur.x += cur.vx * dt;
    cur.y += cur.vy * dt;
  }

  // Leg half-width along the limb: fat short toe, pinching a little at the waist, round blunt pad.
  // root 0.30R, waist 0.16R, tip 0.10R (skirt/web look, not a spider stick).
  function legWidth(s) {
    var w0 = R * 0.30, waist = R * 0.16, w1 = R * 0.10;
    if (s < 0.5) return w0 + (waist - w0) * Math.pow(s * 2, 0.55);
    return waist + (w1 - waist) * Math.pow((s - 0.5) * 2, 1.8);
  }

  // One tapered limb through its joints: thick at the root, pinched at the waist, round pad on the end.
  function drawArm(pts) {
    var n = pts.length;
    var left = [], right = [];
    for (var i = 0; i < n; i++) {
      var p = pts[i];
      var prev = pts[Math.max(0, i - 1)];
      var next = pts[Math.min(n - 1, i + 1)];
      var dx = next.x - prev.x, dy = next.y - prev.y;
      var len = Math.hypot(dx, dy) || 1;
      dx /= len; dy /= len;
      var nx = -dy, ny = dx;
      var w = legWidth(i / (n - 1));
      left.push({ x: p.x + nx * w, y: p.y + ny * w });
      right.push({ x: p.x - nx * w, y: p.y - ny * w });
    }
    ctx.beginPath();
    ctx.moveTo(left[0].x, left[0].y);
    for (var j = 1; j < n; j++) ctx.lineTo(left[j].x, left[j].y);
    for (var k = n - 1; k >= 0; k--) ctx.lineTo(right[k].x, right[k].y);
    ctx.closePath();
    ctx.fillStyle = INK;
    ctx.fill();
    // round blunt pad at the tip
    var tip = pts[n - 1];
    var w1 = R * 0.10;
    ctx.beginPath();
    ctx.ellipse(tip.x, tip.y, w1, w1, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  // The web joining the four legs where they leave the body: one skirt-like sheet with shallow scallops
  // between toes. Ellipse at c+(0,0.86R), 0.52R × 0.34R (bigger than before so roots merge into a hem).
  function drawWeb(ox, oy, sx, sy) {
    ctx.beginPath();
    ctx.ellipse(ox, oy + R * 0.86 * sy, R * 0.52 * sx, R * 0.34 * sy, 0, 0, Math.PI * 2);
    ctx.fillStyle = INK;
    ctx.fill();
  }

  // Where two neighbouring legs leave a real chink at knee/foot, a slim round-cap bridge closes it.
  // Only drawn when the joints are separated (a real gap): where the legs already overlap, adding a
  // fat round-cap stroke bulged past the outline and read as a right-angle block.
  function drawBridges(legs) {
    var touching = R * 0.28 + 5.2;
    var minGap = R * 0.06;
    ctx.lineCap = "round";
    ctx.strokeStyle = INK;
    for (var a = 0; a < legs.length; a++) {
      for (var b = a + 1; b < legs.length; b++) {
        for (var j = 1; j <= 2; j++) {
          var pa = legs[a].cur[j], pb = legs[b].cur[j];
          var d = Math.hypot(pa.x - pb.x, pa.y - pb.y);
          if (d < touching && d > minGap) {
            ctx.beginPath();
            ctx.moveTo(pa.x, pa.y);
            ctx.lineTo(pb.x, pb.y);
            ctx.lineWidth = R * 0.18;
            ctx.stroke();
          }
        }
      }
    }
    // Close the lower pinhole between each inner-neighbor pair (0,1) and (2,3): a small ellipse at the
    // knee+foot midpoint (Goo.swift:703-708). Without it a trapezoid of background shows between a
    // paired leg duo; it stays inside the pair, not a platform across all four feet.
    var pairs = [[0, 1], [2, 3]];
    ctx.fillStyle = INK;
    for (var pi = 0; pi < pairs.length; pi++) {
      var A = legs[pairs[pi][0]].cur, B = legs[pairs[pi][1]].cur;
      var mx = (A[1].x + A[2].x + B[1].x + B[2].x) / 4;
      var my = (A[1].y + A[2].y + B[1].y + B[2].y) / 4;
      ctx.beginPath();
      ctx.ellipse(mx, my, R * 0.17, R * 0.20, 0, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // Reaching strand only appears while working: one slender, tapering arm with a soft S sag and a small
  // round pad — not a flared wedge, and not three parallel whips. Mac keeps three strands reserved for
  // different bearings; the Windows shell currently gets no target direction from set(), so only the
  // middle one is drawn. Root half-width 0.20R, neck 0.06R (floor 1.6px), pad 0.07R; the shaft narrows
  // monotonically and the pad sits 4px inside the edge (not flush against it). Resting states draw none.
  // Reaching is one arm, not three: the reference shot has a single thin limb curving up off the
  // body to hook the pointer. Three of them read as a solid wedge, not a hand.
  var STRANDS = [{ f: 0 }];

  // Catmull-Rom through the given points. The arm's spine is four control points, and a straight
  // lineTo chain across them draws a folded strip, not a limb — that is what made the first attempt
  // look like a fin with a crease in it.
  function splineThrough(pts, count) {
    var out = [], n = pts.length;
    for (var i = 0; i < count; i++) {
      var u = i / (count - 1) * (n - 1);
      var k = Math.min(n - 2, Math.floor(u));
      var t = u - k;
      var p0 = pts[Math.max(0, k - 1)], p1 = pts[k], p2 = pts[k + 1], p3 = pts[Math.min(n - 1, k + 2)];
      var t2 = t * t, t3 = t2 * t;
      out.push({
        x: 0.5 * ((2 * p1.x) + (-p0.x + p2.x) * t + (2 * p0.x - 5 * p1.x + 4 * p2.x - p3.x) * t2 + (-p0.x + 3 * p1.x - 3 * p2.x + p3.x) * t3),
        y: 0.5 * ((2 * p1.y) + (-p0.y + p2.y) * t + (2 * p0.y - 5 * p1.y + 4 * p2.y - p3.y) * t2 + (-p0.y + 3 * p1.y - 3 * p2.y + p3.y) * t3)
      });
    }
    return out;
  }

  function drawStrand(ox, oy, reach, side, st) {
    var f = st && st.f ? st.f : 0;
    var root = { x: ox + side * R * 0.72, y: oy - R * 0.30 + f * R * 0.34 };
    var padR = R * 0.10;
    // Up and out of frame: the Mac arm spans a whole screen and this window is 180 px wide, so it is
    // allowed to leave the canvas and be clipped. Reaching past the frame reads as reaching; a stub
    // that stops inside it reads as part of the body.
    var tip = { x: side > 0 ? W + 16 : -16, y: oy - R * 1.02 + f * R * 0.46 };
    var length = Math.hypot(tip.x - root.x, tip.y - root.y);
    // Goo: sag = (1.5 + sin(clock * 1.3 + i)) * min(1, length / 40) — a long strand bows, a short one
    // barely bends.
    var sag = (1 + Math.sin(performance.now() / 1000 * 1.3 + f * 7)) * Math.min(1, length / 40) * R * 0.10;
    var spine = [
      root,
      { x: root.x + (tip.x - root.x) * 0.30, y: root.y + (tip.y - root.y) * 0.30 - sag * 0.9 },
      { x: root.x + (tip.x - root.x) * 0.64, y: root.y + (tip.y - root.y) * 0.64 + sag * 0.6 },
      tip
    ];
    var path = splineThrough(spine, 18);
    // A strand thins as it stretches: radius * 0.32 * (22 / max(22, length)), floored at 1.7.
    var neck = Math.max(1.7, R * 0.085 * Math.min(1, (R * 1.4) / Math.max(R * 1.4, length)));
    var base = R * 0.145;
    var left = [], right = [];
    for (var i = 0; i < path.length; i++) {
      var p = path[i];
      var prev = path[Math.max(0, i - 1)], next = path[Math.min(path.length - 1, i + 1)];
      var dx = next.x - prev.x, dy = next.y - prev.y;
      var len = Math.hypot(dx, dy) || 1;
      var nx = -dy / len, ny = dx / len;
      var u = i / (path.length - 1);
      var w = base * (1 - u) + neck * u;
      left.push({ x: p.x + nx * w, y: p.y + ny * w });
      right.push({ x: p.x - nx * w, y: p.y - ny * w });
    }
    ctx.beginPath();
    ctx.moveTo(left[0].x, left[0].y);
    for (var j = 1; j < path.length; j++) ctx.lineTo(left[j].x, left[j].y);
    for (var k = path.length - 1; k >= 0; k--) ctx.lineTo(right[k].x, right[k].y);
    ctx.closePath();
    ctx.globalAlpha = Math.min(1, reach);
    ctx.fillStyle = INK;
    ctx.fill();
    // The pad at the far end: that is the part that does the poking.
    ctx.beginPath();
    ctx.ellipse(tip.x, tip.y, padR, padR, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1;
  }
