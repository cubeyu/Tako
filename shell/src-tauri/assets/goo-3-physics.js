  // ---- Springs: landing bounce, per-leg joints, gaze ----

  // Landing bounce: one hop and squash, k=70 / damping=16, settles after ~0.5 s. Impulse is
  // assigned, never accumulated, so repeated landed() calls do not stack velocity.
  var bounce = { x: 0, y: 0, vx: 0, vy: 0, scale: 1, vs: 0 };

  // Per-leg eased joints: each joint springs toward its target, k≈60 / damping≈12.
  function easeJoint(cur, target, k, damping, dt) {
    cur.vx = (cur.vx || 0) + ((target.x - cur.x) * k - (cur.vx || 0) * damping) * dt;
    cur.vy = (cur.vy || 0) + ((target.y - cur.y) * k - (cur.vy || 0) * damping) * dt;
    cur.x += cur.vx * dt;
    cur.y += cur.vy * dt;
  }

  var legs = ARM_ANGLES.map(function (f, k) {
    var target = legTarget(k, 0, 0, 0, C.x, C.y);
    return { f: f, k: k, target: target, cur: target.map(function (p) { return { x: p.x, y: p.y }; }) };
  });

  // Held on a window edge: attached=true means pressed into the puddle. attachDir says which side
  // the held window lies on (+1 right, -1 left); attachMix eases 0..1 on the 0.18 s tau.
  var attached = false;
  var attachDir = 1;
  var attachMix = 0;

  // Gaze: pupil offset toward the pointer, eased on tau 0.12, max 0.43 eye radius.
  var gaze = { x: 0, y: 0 };
  var gazeTarget = { x: 0, y: 0 };

  // Idle breathing phase and random blinking.
  var breathPhase = 0;
  var blinkStart = -10;
  var nextBlink = 2.5 + Math.random() * 3;

  var dragging = false;
