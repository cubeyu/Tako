  // ---- Soft body: 28 points on a spring ring, as Goo.swift does (Goo.count = 28) ----
  // The body is not a fixed ellipse with a separate skirt under it. It is a closed ring of points
  // that each spring toward their place on the outline, are pushed apart from their neighbours, and
  // are then held in by the skin (never further than 0.62R from that place), by the floor, and by
  // whatever edge it is hanging on. Everything else — the strands, the squash, the wobble after a
  // drag — falls out of that ring instead of being animated on top of it.
  var GOO_N = 28;
  var ring = [], ringV = [];
  var bodyV = { x: 0, y: 0 };

  // Held on a window's edge. `landed(true)` in, `landed(false)` out. While held, three strands run
  // from the body to the edge and the skin is pushed off it, which is the shape the Mac app shows.
  var attached = false;
  var attachMix = 0;            // 0 = free on the desktop, 1 = fully hanging on an edge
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
    grabbed:   { eye: "open",  pupil: "normal",    mouth: "smallO",     sx: 1.12, sy: 1.12, cy: 0,     breathAmp: 0.010, breathSpeed: 1.5, armReach: 0, sway: 0.22, flatten: 0 },
    landing:   { eye: "open",  pupil: "normal",    mouth: "smile",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0 },
    thinking:  { eye: "open",  pupil: "constrict", mouth: "smallSmile", sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.015, breathSpeed: 1.2, armReach: 0, sway: 0.08, flatten: 0 },
    speaking:  { eye: "open",  pupil: "normal",    mouth: "speaking",   sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0 },
    working:   { eye: "open",  pupil: "normal",    mouth: "press",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.015, breathSpeed: 1.2, armReach: 1, sway: 0.08, flatten: 0 },
    happy:     { eye: "happy", pupil: "none",     mouth: "openBig",    sx: 1.06, sy: 1.06, cy: 0,     breathAmp: 0.025, breathSpeed: 1.8, armReach: 0, sway: 0.14, flatten: 0 },
    oops:      { eye: "open",  pupil: "normal",    mouth: "frown",      sx: 0.96, sy: 0.98, cy: 0,     breathAmp: 0.012, breathSpeed: 1.1, armReach: 0, sway: 0.10, flatten: 0 },
    sleeping:  { eye: "sleep", pupil: "none",     mouth: "dot",         sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.040, breathSpeed: 1.1, armReach: 0, sway: 0.04, flatten: 0 },
    dizzy:     { eye: "open",  pupil: "spiral",    mouth: "wave",       sx: 1.02, sy: 1.02, cy: 0,     breathAmp: 0.015, breathSpeed: 2.0, armReach: 0, sway: 0.16, flatten: 0 },
    puddle:    { eye: "open",  pupil: "normal",    mouth: "puddleLine", sx: 1.22, sy: 0.55, cy: 0.10,  breathAmp: 0.010, breathSpeed: 1.0, armReach: 0, sway: 0.06, flatten: 1 },
    guilty:    { eye: "open",  pupil: "normal",    mouth: "guilty",     sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.018, breathSpeed: 1.3, armReach: 0, sway: 0.10, flatten: 0 },
    // Recording: same body as idle, constricted pupil and a lit red dot (dot: 1).
    recording:        { eye: "open", pupil: "constrict", mouth: "smile", sx: 1, sy: 1, cy: 0, breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 1 },
    // Paused on: the dot is off, the body keeps the idle look; the state name stays so the UI can say "paused".
    recordingPaused:  { eye: "open", pupil: "normal",    mouth: "smile", sx: 1, sy: 1, cy: 0, breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 }
  };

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
  var STRANDS = [{ f: 0 }];
  function drawStrand(ox, oy, reach, side, st) {
    var root = { x: ox + side * R * 0.55, y: oy + R * 0.24 };
    var padR = R * 0.07;
    var tip = { x: side > 0 ? W - 4 - padR : 4 + padR, y: oy + R * 0.10 };
    var sag = R * 0.04;
    var p1 = { x: root.x + (tip.x - root.x) * 0.33, y: root.y + (tip.y - root.y) * 0.33 - sag * 0.4 };
    var p2 = { x: root.x + (tip.x - root.x) * 0.66, y: root.y + (tip.y - root.y) * 0.66 + sag };
    var pts = [root, p1, p2, tip];
    var neck = Math.max(1.6, R * 0.06);
    var widths = [R * 0.20, R * 0.10, neck, padR];
    var n = pts.length, left = [], right = [];
    for (var i = 0; i < n; i++) {
      var p = pts[i];
      var prev = pts[Math.max(0, i - 1)], next = pts[Math.min(n - 1, i + 1)];
      var dx = next.x - prev.x, dy = next.y - prev.y;
      var len = Math.hypot(dx, dy) || 1;
      var nx = -dy / len, ny = dx / len;
      left.push({ x: p.x + nx * widths[i], y: p.y + ny * widths[i] });
      right.push({ x: p.x - nx * widths[i], y: p.y - ny * widths[i] });
    }
    ctx.beginPath();
    ctx.moveTo(left[0].x, left[0].y);
    for (var j = 1; j < n; j++) ctx.lineTo(left[j].x, left[j].y);
    for (var k = n - 1; k >= 0; k--) ctx.lineTo(right[k].x, right[k].y);
    ctx.closePath();
    ctx.globalAlpha = reach;
    ctx.fillStyle = INK;
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(tip.x, tip.y, padR, padR, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1;
  }
