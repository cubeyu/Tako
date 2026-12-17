  // Eased numeric copy of the target state; `dot` rides its own line.
  function cloneDef(d) {
    return { sx: d.sx, sy: d.sy, cy: d.cy, breathAmp: d.breathAmp, breathSpeed: d.breathSpeed,
             armReach: d.armReach, sway: d.sway, flatten: d.flatten, dot: d.dot || 0 };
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

  function frame(now) {
    // `__gooTime` is a test-only clock override (ms); the shipped build leaves it null.
    var t = (window.__gooTime != null ? window.__gooTime : now) / 1000;
    var dt = Math.min(0.05, frame.last ? t - frame.last : 0.016);
    frame.last = t;

    // Re-check the backing store in case the WebView reports a different DPR after first layout.
    syncBacking();
    // Clear the whole backing store every frame: a retired limb must not linger as a ghost.
    ctx.clearRect(0, 0, W, H);

    // Ease numeric state on the 0.18 s exponential tau; `blend` = 1 - exp(-dt/tau).
    var target = STATES[current];
    var tau = TRANSITION;
    var blend = 1 - Math.exp(-dt / tau);

    // Held on an edge pulls the silhouette toward the puddle: 1.22× wide, 0.55× tall, sink 0.10R.
    var pud = STATES.puddle;
    function effNum(k) { return target[k] + (pud[k] - target[k]) * attachMix; }
    ["sx", "sy", "cy", "breathAmp", "breathSpeed", "armReach", "sway", "flatten"].forEach(function (k) {
      cur[k] += (effNum(k) - cur[k]) * blend;
    });
    cur.dot += ((target.dot || 0) - cur.dot) * blend;

    // Gaze eases back to center when not looking; glance keeps it on the pointer.
    gazeTarget.x = (current === "glance") ? gazeTarget.x : 0;
    gazeTarget.y = (current === "glance") ? gazeTarget.y : 0;
    gaze.x += (gazeTarget.x - gaze.x) * (1 - Math.exp(-dt / 0.12));
    gaze.y += (gazeTarget.y - gaze.y) * (1 - Math.exp(-dt / 0.12));

    // Breathing: a slow in/out; the bounce spring rides on top of it. Reduced motion holds one frame.
    var breath = reduceMotion ? 1 : 1 + cur.breathAmp * Math.sin(t * cur.breathSpeed + breathPhase);
    bounce.vy += ((0 - bounce.y) * 70 - bounce.vy * 16) * dt;
    bounce.y += bounce.vy * dt;
    bounce.vs += ((1 - bounce.scale) * 70 - bounce.vs * 16) * dt;
    bounce.scale += bounce.vs * dt;

    // Attach mix eases on the same 0.18 s tau: stuck to the edge it melts into the puddle.
    attachMix += ((attached ? 1 : 0) - attachMix) * blend;

    var ox = C.x + bounce.x;
    var oy = C.y + bounce.y + cur.cy * R;
    var scale = breath * bounce.scale;
    var sx = cur.sx * scale;
    var sy = cur.sy * scale;

    // Contact shadow: one faint ellipse under the body, R*0.85 × 5, black alpha 0.14. Nothing else.
    ctx.beginPath();
    ctx.ellipse(ox, C.y + R * 0.95, R * 0.85, 5, 0, 0, Math.PI * 2);
    ctx.fillStyle = SHADOW;
    ctx.fill();

    // Legs: retarget each frame, ease the joints so the trail follows with spring k≈60 / damping≈12.
    // The puddle keeps the four splayed toes + web skirt under the flattened body (Mac: hasLegs = !puddle
    // gates the reach-strand branch, not the toes); hiding them reads as a bare black egg.
    for (var a = 0; a < legs.length; a++) {
      var leg = legs[a];
      leg.target = legTarget(leg.k, t, cur.sway, cur.flatten, ox, oy);
      for (var j = 0; j < leg.cur.length; j++) {
        easeJoint(leg.cur[j], leg.target[j], 60, 12, dt);
      }
      drawArm(leg.cur);
    }
    drawBridges(legs);
    drawWeb(ox, oy, sx, sy);

    // Body: one closed ellipse, pure ink. No scale transform beyond the state sx/sy.
    ctx.beginPath();
    ctx.ellipse(ox, oy, R * sx, R * sy, 0, 0, Math.PI * 2);
    ctx.fillStyle = INK;
    ctx.fill();

    // Recording indicator: lit dot upper-right outside the body, alpha from the eased `cur.dot`.
    if (cur.dot > 0.01) {
      ctx.globalAlpha = cur.dot;
      ctx.beginPath();
      ctx.arc(ox + R * 0.92, oy - R * 0.78, R * 0.16, 0, Math.PI * 2);
      ctx.fillStyle = REC_DOT;
      ctx.fill();
      ctx.globalAlpha = 1;
    }

    // Reaching strand (working only) sits over the body, stretched to the frame edge.
    if (cur.armReach > 0.01) {
      for (var s = 0; s < STRANDS.length; s++) drawStrand(ox, oy, cur.armReach, 1, STRANDS[s]);
    }

    // Blink: eyelids ride the same shape; closed is a short squashed eye. Only open eyes blink.
    var lid = 1;
    if (target.eye === "open" && !reduceMotion) {
      if (t > nextBlink) { blinkStart = t; nextBlink = t + 2.5 + Math.random() * 3; }
      var bu = (t - blinkStart) / 0.14;
      if (bu >= 0 && bu <= 1) lid = 1 - Math.sin(Math.PI * bu) * 0.85;
    }

    drawHighlight(ox, oy, R * scale, cur.sx, cur.sy);

    // Face: crossfade old and new categorical kinds across TRANSITION seconds.
    var eyeMix = Math.min(1, (t - eyeFrom) / TRANSITION);
    var mouthMix = Math.min(1, (t - mouthFrom) / TRANSITION);
    // Held on a window, the face leans that way: it looks at the thing it hangs on.
    var look = attachDir * R * 0.10 * attachMix;
    var eyeL = { x: ox - R * 0.33 + look, y: oy - R * 0.02 };
    var eyeR = { x: ox + R * 0.33 + look, y: oy + R * 0.05 };
    var pupilKind = target.pupil;

    if (eyeMix < 1) {
      drawEyeKind(eyePrev, eyeL.x, eyeL.y, R * 0.30, R * 0.37, lid, pupilKind, gaze.x, gaze.y, t, 1 - eyeMix);
      drawEyeKind(eyePrev, eyeR.x, eyeR.y, R * 0.25, R * 0.32, lid, pupilKind, gaze.x, gaze.y, t, 1 - eyeMix);
    }
    drawEyeKind(target.eye, eyeL.x, eyeL.y, R * 0.30, R * 0.37, lid, pupilKind, gaze.x, gaze.y, t, eyeMix);
    drawEyeKind(target.eye, eyeR.x, eyeR.y, R * 0.25, R * 0.32, lid, pupilKind, gaze.x, gaze.y, t, eyeMix);

    if (mouthMix < 1) drawMouthKind(mouthPrev, ox, oy, R, t, 1 - mouthMix);
    drawMouthKind(target.mouth, ox, oy, R, t, mouthMix);

    if (current === "sleeping") drawSleepZ(ox, oy, R, t);

    frame.raf = requestAnimationFrame(frame);
  }

  // Pause the loop when the page is hidden; resume when it comes back.
  frame.raf = null;
  function start() { if (!frame.raf) frame.raf = requestAnimationFrame(frame); }
  function stop() { if (frame.raf) { cancelAnimationFrame(frame.raf); frame.raf = null; } }
  document.addEventListener("visibilitychange", function () { document.hidden ? stop() : start(); });
  window.addEventListener("pagehide", stop);

  // The one small API Rust calls after a drop. Signatures are frozen.
  window.tako = {
    // Ink burst kept as a silent stub: no spilt-ink scene on the Windows side.
    ink: function () {},
    // Retained for API compatibility; the shell pushes the held side through attach().
    side: function () {},
    // Which edge it is pressed on: +1 the window lies to the right, -1 to the left.
    attach: function (dir) { attachDir = dir < 0 ? -1 : 1; },
    landed: function (stuck) {
      // Impulse, not a stack: repeated drops reset the hop instead of adding velocity. One bounce per call.
      bounce.vy = -1.6;
      bounce.vs = -0.16;
      attached = !!stuck;
    },
    set: function (state) { setState(state); },
    state: function () { return current; }
  };

  // Drag: the page hands the window to the system through the existing `drag_start` command.
  function invoke(cmd) {
    var internals = window.__TAURI_INTERNALS__;
    if (internals && typeof internals.invoke === "function") {
      internals.invoke(cmd).catch(function () {});
    }
  }

  canvas.addEventListener("mousedown", function (e) {
    e.preventDefault();
    dragging = true;
    invoke("drag_start");
  });
  window.addEventListener("mouseup", function () { dragging = false; });
  window.addEventListener("blur", function () { dragging = false; });

  // Pointer position feeds the glance gaze; clamped later to 0.43 eye radius.
  window.addEventListener("mousemove", function (e) {
    var dx = e.clientX - C.x, dy = e.clientY - C.y;
    var len = Math.hypot(dx, dy) || 1;
    var max = R * 0.43;
    gazeTarget.x = Math.max(-max, Math.min(max, dx / len * max));
    gazeTarget.y = Math.max(-max, Math.min(max, dy / len * max));
  });

  // Double click only: a single press must not open the panel.
  canvas.addEventListener("dblclick", function (e) {
    e.preventDefault();
    invoke("open_panel");
  });

  start();
