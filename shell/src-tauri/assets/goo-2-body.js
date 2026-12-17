  // ---- States (BRIEF §4) ----
  // Numeric fields are eased on the 0.18 s exponential tau; categorical eye/mouth kinds crossfade.
  var STATES = {
    idle:      { eye: "open",  pupil: "normal",    mouth: "smile",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 },
    glance:    { eye: "open",  pupil: "normal",    mouth: "smile",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 },
    nibble:    { eye: "open",  pupil: "normal",    mouth: "nibble",     sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 },
    grabbed:   { eye: "open",  pupil: "constrict", mouth: "smallO",     sx: 0.98, sy: 1.30, cy: -0.06, breathAmp: 0.008, breathSpeed: 1.5, armReach: 0, sway: 0.30, flatten: 0, dot: 0 },
    landing:   { eye: "open",  pupil: "normal",    mouth: "smile",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 },
    thinking: { eye: "open",  pupil: "constrict", mouth: "smallSmile", sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.015, breathSpeed: 1.2, armReach: 0, sway: 0.08, flatten: 0, dot: 0 },
    speaking:  { eye: "open",  pupil: "normal",    mouth: "speaking",   sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 },
    working:   { eye: "open",  pupil: "normal",    mouth: "press",      sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.015, breathSpeed: 1.2, armReach: 1.9, sway: 0.08, flatten: 0, dot: 0 },
    happy:     { eye: "happy", pupil: "none",     mouth: "openBig",    sx: 1.06, sy: 1.06, cy: 0,     breathAmp: 0.025, breathSpeed: 1.8, armReach: 0, sway: 0.14, flatten: 0, dot: 0 },
    oops:      { eye: "open",  pupil: "normal",    mouth: "frown",      sx: 0.96, sy: 0.98, cy: 0,     breathAmp: 0.012, breathSpeed: 1.1, armReach: 0, sway: 0.10, flatten: 0, dot: 0 },
    sleeping:  { eye: "sleep", pupil: "none",     mouth: "dot",        sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.040, breathSpeed: 1.1, armReach: 0, sway: 0.04, flatten: 0, dot: 0 },
    dizzy:     { eye: "open",  pupil: "spiral",    mouth: "wave",       sx: 1.02, sy: 1.02, cy: 0,     breathAmp: 0.015, breathSpeed: 2.0, armReach: 0, sway: 0.30, flatten: 0, dot: 0 },
    // Puddle: 1.22× wide, 0.55× tall, center sinks 0.10R; legs flatten and splay into the spread.
    puddle:    { eye: "open",  pupil: "normal",    mouth: "puddleLine", sx: 1.22, sy: 0.55, cy: 0.10,  breathAmp: 0.000, breathSpeed: 1.2, armReach: 0, sway: 0.06, flatten: 1, dot: 0 },
    guilty:    { eye: "open",  pupil: "normal",    mouth: "guilty",     sx: 1,    sy: 1,    cy: 0,     breathAmp: 0.018, breathSpeed: 1.3, armReach: 0, sway: 0.10, flatten: 0, dot: 0 },
    // Bridge-driven recording indicator: face stays idle; the lit dot is the only change.
    recording:        { eye: "open", pupil: "normal", mouth: "smile", sx: 1, sy: 1, cy: 0, breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 1 },
    recordingPaused:  { eye: "open", pupil: "normal", mouth: "smile", sx: 1, sy: 1, cy: 0, breathAmp: 0.020, breathSpeed: 1.5, armReach: 0, sway: 0.12, flatten: 0, dot: 0 }
  };

  var current = "idle";
  var TRANSITION = 0.18; // seconds: numeric state eases on this tau; eye/mouth crossfade over the same window.

  var reduceMotion = false;
  var mq = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  function readMotion() { reduceMotion = !!(mq && mq.matches); }
  readMotion();
  if (mq && typeof mq.addEventListener === "function") mq.addEventListener("change", readMotion);

  // Four legs: f = k − 1.5 (k=0..3). Hip (cx+f·0.256R, cy+0.62R); foot (cx+f·0.476R+wiggle,
  // cy+1.24R), wiggle = sin(t·9+k·1.7)·0.14R. Only ~0.24R shows below the body; tips stay in the 180 box.
  var ARM_ANGLES = [-1.5, -0.5, 0.5, 1.5];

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
      // Puddle: legs splay outward into the spread — knee 0.64R, foot 0.73R, all at oy+0.78R.
      // They still draw below the flattened body as a skirt of toes with notches between pairs.
      var flat = Math.min(1, flatten);
      for (var i = 1; i < pts.length; i++) {
        var hx = ox + side * (0.55 * R + i * 0.09 * R);
        var hy = oy + 0.78 * R;
        pts[i].x = pts[i].x * (1 - flat) + hx * flat;
        pts[i].y = pts[i].y * (1 - flat) + hy * flat;
      }
    }
    return pts;
  }

  // Leg half-width along the limb: root 0.30R, waist 0.16R, tip 0.10R; blunt round pad at the tip.
  function legWidth(s) {
    var w0 = R * 0.30, waist = R * 0.16, w1 = R * 0.10;
    if (s < 0.5) return w0 + (waist - w0) * Math.pow(s * 2, 0.55);
    return waist + (w1 - waist) * Math.pow((s - 0.5) * 2, 1.8);
  }

  // One tapered limb through its joints: fat at the root, pinched at the waist, round pad on the end.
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
    // Round blunt pad at the tip, same radius as the tip width.
    var tip = pts[n - 1];
    var w1 = R * 0.10;
    ctx.beginPath();
    ctx.ellipse(tip.x, tip.y, w1, w1, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  // The web joining the four roots: one skirt-like sheet, ellipse at c+(0,0.86R), 0.52R × 0.34R.
  // Drawn below the body and above the legs; shallow scallops only between toes.
  function drawWeb(ox, oy, sx, sy) {
    ctx.beginPath();
    ctx.ellipse(ox, oy + R * 0.86 * sy, R * 0.52 * sx, R * 0.34 * sy, 0, 0, Math.PI * 2);
    ctx.fillStyle = INK;
    ctx.fill();
  }

  // Close a real chink between neighbouring legs with a slim round-cap stroke; pinholes between the
  // inner pair (0,1) and (2,3) get a small ellipse that stays inside the pair, not a platform across all four.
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

  // ---- Reaching strand (working only): one slender arm, reserved for the middle bearing. ----
  // Root c+dir·0.55R; root half-width 0.20R, neck 0.06R (floor 1.6px), pad 0.07R; the tip stops
  // 4px inside the edge so the round pad stays whole. Resting states draw none.
  var STRANDS = [{ f: 0 }];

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
    var extend = Math.min(1, Math.max(0, (reach - 0.3) / 1.0));
    if (extend <= 0) return;
    var root = { x: ox + side * R * 0.55, y: oy - R * 0.10 + f * R * 0.10 };
    var padR = R * 0.07;
    // Pad outer edge stops 4px inside the frame, whole pad visible.
    var tipX = side > 0 ? W - 4 - padR : 4 + padR;
    var tip = { x: tipX, y: oy - R * 0.55 + f * R * 0.14 };
    var length = Math.hypot(tip.x - root.x, tip.y - root.y);
    var sag = (reduceMotion ? 0 : 0.04 * R) * Math.min(1, length / 40);
    var spine = [
      root,
      { x: root.x + (tip.x - root.x) * 0.30, y: root.y + (tip.y - root.y) * 0.30 - sag },
      { x: root.x + (tip.x - root.x) * 0.64, y: root.y + (tip.y - root.y) * 0.64 + sag * 0.6 },
      tip
    ];
    var path = splineThrough(spine, 18);
    var neck = Math.max(1.6, R * 0.06);
    var base = R * 0.20;
    var left = [], right = [];
    for (var i = 0; i < path.length; i++) {
      var p = path[i];
      var prev = path[Math.max(0, i - 1)], next = path[Math.min(path.length - 1, i + 1)];
      var dx = next.x - prev.x, dy = next.y - prev.y;
      var l = Math.hypot(dx, dy) || 1;
      var nx = -dy / l, ny = dx / l;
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
    ctx.globalAlpha = extend;
    ctx.fillStyle = INK;
    ctx.fill();
    // Round pad at the far end, 0.07R, kept 4px inside the edge.
    ctx.beginPath();
    ctx.ellipse(tip.x, tip.y, padR, padR, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1;
  }
