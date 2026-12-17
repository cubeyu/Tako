  function frame(now) {
    var t = now / 1000;
    var dt = Math.min(0.05, frame.last ? t - frame.last : 0.016);
    frame.last = t;

    // Clear the whole backing store every frame: a retired limb must not linger as a ghost.
    ctx.clearRect(0, 0, W, H);

    // Ease the numeric state toward the target; tau 0.18s keeps morphs soft instead of hard cutting.
    var target = STATES[current];
    var tau = TRANSITION;
    var blend = 1 - Math.exp(-dt / tau);
    ["sx", "sy", "cy", "breathAmp", "breathSpeed", "armReach", "sway", "flatten"].forEach(function (k) {
      cur[k] += (target[k] - cur[k]) * blend;
    });
    // The dot is eased on the same 0.18s tau as the body: a hard on/off would flicker the indicator;
    // old states have no dot, so `target.dot || 0` keeps it zero instead of NaN.
    cur.dot += ((target.dot || 0) - cur.dot) * blend;

    // Gaze eases back to center when not looking; glance keeps it on the pointer.
    gazeTarget.x = (current === "glance") ? gazeTarget.x : 0;
    gazeTarget.y = (current === "glance") ? gazeTarget.y : 0;
    gaze.x += (gazeTarget.x - gaze.x) * (1 - Math.exp(-dt / 0.12));
    gaze.y += (gazeTarget.y - gaze.y) * (1 - Math.exp(-dt / 0.12));

    // Breathing: a slow in/out; the bounce spring rides on top of it. Reduced motion holds one static frame.
    var breath = reduceMotion ? 1 : 1 + cur.breathAmp * Math.sin(t * cur.breathSpeed + breathPhase);
    bounce.vy += ((0 - bounce.y) * 70 - bounce.vy * 16) * dt;
    bounce.y += bounce.vy * dt;
    bounce.vs += ((1 - bounce.scale) * 70 - bounce.vs * 16) * dt;
    bounce.scale += bounce.vs * dt;

    // Held on an edge: it does not step back and grow limbs. It sinks and spreads — wider, flatter,
    // a little lower — so the silhouette reads as something melting onto the glass. Same eased mix
    // drives the toes in drawGrip.
    attachMix += ((attached ? 1 : 0) - attachMix) * (1 - Math.exp(-dt / 0.22));

    // A fling presses in fast (0.10 s) and lets go slowly; a peek slides out and back; the stagger is a
    // straight sinusoid, the same 5 rad/s the Mac body is pushed with.
    splat += ((current === "splat" ? 1 : 0) - splat) * (1 - Math.exp(-dt / 0.10));
    peek += ((current === "peek" ? 1 : 0) - peek) * (1 - Math.exp(-dt / 0.16));
    var stagger = (current === "dizzy" && !reduceMotion) ? Math.sin(t * 5) * R * 0.20 : 0;

    // Blended toward the puddle. Whatever state it is in, holding an edge pulls the silhouette toward
    // the flattened splat (sx 1.34 / sy 0.54 / cy 0.16 / flatten 1.6 — the numbers `puddle` itself
    // carries) and slides it into the frame, so the window crops half of it. That is the "melted onto
    // the glass" read; limbs hanging in mid-air was the earlier, wrong one.
    // Holding an edge is a lean, not a spill: the Mac body keeps its bun and only sags a little onto
    // the frame. Flattening it to the puddle numbers (1.34 x 0.54) produced the black pancake the
    // desktop showed — wide, thin, and with the eyes riding a stripe instead of a face.
    var eSx = cur.sx + (1.06 - cur.sx) * attachMix;
    var eSy = cur.sy + (0.92 - cur.sy) * attachMix;
    var eCy = cur.cy + (0.06 - cur.cy) * attachMix;
    var eFl = cur.flatten + (0.30 - cur.flatten) * attachMix;
    // The nudge into the frame follows the side the window is on: +1 slides right onto a window
    // that holds the left edge, -1 mirrors it. Hard-coded rightwards was why a left-edge hold looked
    // like it was peeling away from the window.
    var ox = C.x + bounce.x + 18 * attachMix * attachDir + stagger + peekDir * peek * R * 1.85;
    var oy = C.y + bounce.y + eCy * R;
    var scale = breath * bounce.scale;
    var sx = eSx * scale;
    var sy = eSy * scale;

    // Contact shadow: a faint ellipse under the body, not a card or a panel.
    ctx.beginPath();
    ctx.ellipse(ox, C.y + R * 0.95, R * 0.85 * eSx * (1 + 0.55 * splat), 5 * (1.6 - eSy), 0, 0, Math.PI * 2);
    ctx.fillStyle = SHADOW;
    ctx.fill();

    // Legs: retarget each frame, ease the joints so the trail follows with spring k≈60 / damping≈12.
    for (var a = 0; a < legs.length; a++) {
      var leg = legs[a];
      leg.target = legTarget(leg.k, t, reduceMotion ? 0 : cur.sway * (1 - attachMix), eFl, ox, oy);
      for (var j = 0; j < leg.cur.length; j++) {
        easeJoint(leg.cur[j], leg.target[j], 60, 12, dt);
      }
      drawArm(leg.cur);
    }

    // Bridges close the gaps between neighbouring legs, then the web merges their roots under the body.
    drawBridges(legs);
    drawWeb(ox, oy, sx, sy);

    // Soft body: the ring is stepped first, then drawn as one closed Catmull-Rom skin. No scale
    // transform here — the ring already carries the state's sx/sy, so a squash moves the outline's
    // points instead of stretching the whole drawing (which would take the eyes with it).
    stepRing(t, dt, ox, oy, sx, sy);
    skinPath(smoothedRing());
    ctx.fillStyle = INK;
    ctx.fill();
    // On a dark window the body is the same black as the glass and only the eyes read — the desktop
    // showed two eyes floating with no shape under them. The Mac body answers this with `onDark`: a
    // 1 pt white 28% stroke round the skin, switched on by sampling the window behind it. Drawing it
    // always costs nothing on light backgrounds (a white line on white paper) and keeps a silhouette
    // on dark ones, so it does not need the sampling.
    ctx.strokeStyle = "rgba(255,255,255,0.26)";
    ctx.lineWidth = Math.max(1, R * 0.017);
    ctx.stroke();

    // Recording indicator: dot on the upper-right outside the body, alpha from the eased `cur.dot`;
    // nothing drawn while eased to zero. Radius 0.16R, kept inside the canvas bounds.
    if (cur.dot > 0.01) {
      ctx.globalAlpha = cur.dot;
      ctx.beginPath();
      ctx.arc(ox + R * 0.92, oy - R * 0.78, R * 0.16, 0, Math.PI * 2);
      ctx.fillStyle = REC_DOT;
      ctx.fill();
      ctx.globalAlpha = 1;
    }

    // Held on an edge: the three strands come out over the body, before the face goes on.
    drawGrip(t, ox, oy, attachMix);

    // Reaching strands (working only) sit over the body, stretched to the frame edge.
    if (cur.armReach > 0.01) {
      for (var s = 0; s < STRANDS.length; s++) drawStrand(ox, oy, cur.armReach, 1, STRANDS[s]);
    }

    // Blink: eyelids ride the same shape; closed is just a short squashed eye. Only open eyes blink.
    var lid = 1;
    if (target.eye === "open" && !reduceMotion) {
      if (t > nextBlink) { blinkStart = t; nextBlink = t + 2.5 + Math.random() * 3; }
      var bu = (t - blinkStart) / 0.14;
      if (bu >= 0 && bu <= 1) lid = 1 - Math.sin(Math.PI * bu) * 0.85;
    }

    drawHighlight(ox, oy, R * scale, eSx, eSy);

    // Face: crossfade old and new categorical kinds across TRANSITION seconds.
    var eyeMix = Math.min(1, (t - eyeFrom) / TRANSITION);
    var mouthMix = Math.min(1, (t - mouthFrom) / TRANSITION);
    // Held on a window, the whole face leans that way: it looks at the thing it is hanging on, not
    // past the edge of the screen.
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

    // Spilt ink sits above everything: it came out of the body, so it covers it on the way out.
    for (var q = inkDrops.length - 1; q >= 0; q--) {
      var drop = inkDrops[q];
      drop.life -= dt;
      if (drop.life <= 0) {
        inkDrops.splice(q, 1);
        continue;
      }
      drop.x += drop.vx * dt;
      drop.y += drop.vy * dt;
      var drag = 1 - 2.4 * dt;
      drop.vx *= drag;
      drop.vy *= drag;
      var left = drop.life / drop.max;
      ctx.beginPath();
      ctx.arc(drop.x, drop.y, drop.r * (1.85 - 0.85 * left), 0, Math.PI * 2);
      ctx.fillStyle = "rgba(14,14,15," + (0.96 * left).toFixed(3) + ")";
      ctx.fill();
    }

    frame.raf = requestAnimationFrame(frame);
  }

  // Pause the loop when the page is hidden; resume when it comes back.
  frame.raf = null;
  function start() { if (!frame.raf) frame.raf = requestAnimationFrame(frame); }
  function stop() { if (frame.raf) { cancelAnimationFrame(frame.raf); frame.raf = null; } }
  document.addEventListener("visibilitychange", function () { document.hidden ? stop() : start(); });
  window.addEventListener("pagehide", stop);

  // The one small API Rust calls after a drop: true = held on a window, false = down on the desktop.
  window.tako = {
    // Poked: a burst of ink out of the body, thrown away from the pointer. Each drop is its own little
    // projectile, slowed by drag, fading as it goes.
    ink: function (count, dirX, dirY) {
      var n = count || 8;
      var base = Math.atan2(dirY || 0, dirX || 1);
      for (var i = 0; i < n; i++) {
        var angle = base + (Math.random() - 0.5) * 1.6;
        var speed = 90 + Math.random() * 180;
        var life = 0.55 + Math.random() * 0.5;
        inkDrops.push({
          x: C.x - R * 0.62, y: C.y + R * 0.12,
          vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
          r: 2.2 + Math.random() * 3.6,
          life: life, max: life
        });
      }
    },
    // Which edge it is hanging off, for the peek state: -1 the left, +1 the right.
    side: function (dir) {
      peekDir = dir < 0 ? -1 : 1;
    },
    // Which edge it is pressed on: the window lies to the right of the canvas (+1) or to the left (-1).
    // Pushed from goo.rs alongside `landed`, so the toes always press the side that holds it.
    attach: function (dir) {
      attachDir = dir < 0 ? -1 : 1;
    },
    landed: function (stuck) {
      // Impulse, not a stack: repeated drops reset the hop instead of adding velocity. One bounce per call.
      bounce.vy = -1.6;
      bounce.vs = -0.16;
      // `stuck` used to be dropped on the floor, which is why holding a window changed nothing on
      // screen: the body stayed a free circle. It now decides whether the three strands reach out.
      var was = attached;
      attached = !!stuck;
      if (attached && !was) {
        // It meets the edge: the left of the skin is shoved back off it, so the body rebounds a little.
        for (var i = 0; i < GOO_N; i++) {
          if (ring[i].x < C.x) ringV[i].x += 30;
        }
      }
    },
    // State machine entry: idle/glance/nibble/grabbed/landing/thinking/speaking/working/happy/oops/sleeping/dizzy/puddle/guilty/recording/recordingPaused.
    set: function (state) { setState(state); },
    state: function () { return current; }
  };

  // Drag: the page hands the window to the system through the existing `drag_start` command; the soft body trails behind.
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
