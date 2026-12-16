  // The wet crescent just inside the upper-left skin: swelling in the middle, fading to points (GooDrawing.highlight).
  // `rx`/`ry` squash it with the body: when the shape is pressed flat the crescent has to ride the same
  // ellipse, otherwise it floats off the skin into empty space.
  function drawHighlight(ox, oy, r, rx, ry) {
    if (rx === undefined) rx = 1;
    if (ry === undefined) ry = 1;
    var a0 = Math.PI * 1.25, a1 = Math.PI * 1.40;
    var steps = 12;
    var outer = [], inner = [];
    for (var s = 0; s <= steps; s++) {
      var u = s / steps;
      var a = a0 + (a1 - a0) * u;
      var thick = r * 0.11 * Math.sin(u * Math.PI);
      var ro = r * 0.86;
      var ri = ro - thick;
      outer.push({ x: ox + Math.cos(a) * ro * rx, y: oy + Math.sin(a) * ro * ry });
      inner.push({ x: ox + Math.cos(a) * ri * rx, y: oy + Math.sin(a) * ri * ry });
    }
    ctx.beginPath();
    ctx.moveTo(outer[0].x, outer[0].y);
    for (var i = 1; i < outer.length; i++) ctx.lineTo(outer[i].x, outer[i].y);
    for (var j = inner.length - 1; j >= 0; j--) ctx.lineTo(inner[j].x, inner[j].y);
    ctx.closePath();
    ctx.fillStyle = GLOSS;
    ctx.fill();
  }

  // ---- Eyes ----
  // Open eye: white ellipse, pupil eased toward gaze, catchlight upper-left of the pupil.
  function drawOpenEye(ex, ey, rx, ry, lid, pupilKind, gazeX, gazeY, t, alpha) {
    ry = Math.max(0.7, ry * lid);
    ctx.globalAlpha = alpha;
    ctx.beginPath();
    ctx.ellipse(ex, ey, rx, ry, 0, 0, Math.PI * 2);
    ctx.fillStyle = EYE_WHITE;
    ctx.fill();

    if (pupilKind === "none") { ctx.globalAlpha = 1; return; }

    var px = ex + gazeX * rx * 0.43;
    var py = ey + ry * 0.07 + gazeY * rx * 0.43;

    if (pupilKind === "spiral") {
      // Dizzy: pupil becomes a slowly turning spiral (Swift drawFace: while a < 14, step 0.45, radius a*size*0.06).
      var rot = reduceMotion ? 0.5 : t * 1.5;
      var size = rx;
      ctx.beginPath();
      var a = 0;
      while (a < 14) {
        a += 0.45;
        var rad = a * size * 0.06;
        var sx2 = px + Math.cos(a + rot) * rad;
        var sy2 = py + Math.sin(a + rot) * rad;
        if (a === 0.45) ctx.moveTo(sx2, sy2); else ctx.lineTo(sx2, sy2);
      }
      ctx.strokeStyle = INK;
      ctx.lineWidth = Math.max(0.9, R * 0.055);
      ctx.lineCap = "round";
      ctx.stroke();
      ctx.globalAlpha = 1;
      return;
    }

    var pr = rx * 0.5 * (pupilKind === "constrict" ? 0.8 : 1);
    ctx.beginPath();
    ctx.ellipse(px, py, pr, pr, 0, 0, Math.PI * 2);
    ctx.fillStyle = INK;
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(px - pr * 0.32, py - pr * 0.36, pr * 0.27, pr * 0.27, 0, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff";
    ctx.fill();
    ctx.globalAlpha = 1;
  }

  // Happy: two upward squeezed arcs (Swift: crescent between control 0,-1.2w and 0,-0.45w).
  function drawHappyEye(ex, ey, w, alpha) {
    ctx.globalAlpha = alpha;
    ctx.beginPath();
    ctx.moveTo(ex - w, ey + w * 0.2);
    ctx.quadraticCurveTo(ex, ey - w * 1.2, ex + w, ey + w * 0.2);
    ctx.quadraticCurveTo(ex, ey - w * 0.45, ex - w, ey + w * 0.2);
    ctx.closePath();
    ctx.fillStyle = EYE_WHITE;
    ctx.fill();
    ctx.globalAlpha = 1;
  }

  // Sleeping: two soft downward closed curves (Swift: control 0,0.7w then 0,0.32w).
  function drawSleepEye(ex, ey, w, alpha) {
    ctx.globalAlpha = alpha;
    ctx.beginPath();
    ctx.moveTo(ex - w, ey);
    ctx.quadraticCurveTo(ex, ey + w * 0.7, ex + w, ey);
    ctx.quadraticCurveTo(ex, ey + w * 0.32, ex - w, ey);
    ctx.closePath();
    ctx.fillStyle = EYE_WHITE;
    ctx.fill();
    ctx.globalAlpha = 1;
  }

  function drawEyeKind(kind, ex, ey, rx, ry, lid, pupilKind, gx, gy, t, alpha) {
    if (kind === "happy") drawHappyEye(ex, ey, rx, alpha);
    else if (kind === "sleep") drawSleepEye(ex, ey, rx, alpha);
    else drawOpenEye(ex, ey, rx, ry, lid, pupilKind, gx, gy, t, alpha);
  }

  // ---- Mouths (m = (ox, oy + 0.5R)); white on ink per Swift mouth.fillColor ----
  function drawMouthKind(kind, ox, oy, r, t, alpha) {
    var mx = ox, my = oy + r * 0.5;
    ctx.globalAlpha = alpha;

    if (kind === "smile") {
      ctx.beginPath();
      ctx.moveTo(mx - r * 0.19, my);
      ctx.quadraticCurveTo(mx, my + r * 0.16, mx + r * 0.19, my);
      ctx.strokeStyle = "rgba(255,255,255,0.12)";
      ctx.lineWidth = 1.2;
      ctx.lineCap = "round";
      ctx.stroke();
    } else if (kind === "smallSmile") {
      ctx.beginPath();
      ctx.moveTo(mx - r * 0.10, my);
      ctx.quadraticCurveTo(mx, my + r * 0.03, mx + r * 0.10, my);
      ctx.strokeStyle = "rgba(255,255,255,0.12)";
      ctx.lineWidth = 1.1;
      ctx.lineCap = "round";
      ctx.stroke();
    } else if (kind === "openBig") {
      // Happy wide open smile (Swift: -0.24R..0.24R, lower control 0,0.36R).
      ctx.beginPath();
      ctx.moveTo(mx - r * 0.24, my - r * 0.02);
      ctx.quadraticCurveTo(mx, my + r * 0.05, mx + r * 0.24, my - r * 0.02);
      ctx.quadraticCurveTo(mx, my + r * 0.36, mx - r * 0.24, my - r * 0.02);
      ctx.closePath();
      ctx.fillStyle = "rgba(255,255,255,0.9)";
      ctx.fill();
    } else if (kind === "frown") {
      // Oops: an awkward little frown (Swift: control 0,-0.04R, back 0,0.04R).
      ctx.beginPath();
      ctx.moveTo(mx - r * 0.15, my + r * 0.08);
      ctx.quadraticCurveTo(mx, my - r * 0.04, mx + r * 0.15, my + r * 0.08);
      ctx.quadraticCurveTo(mx, my + r * 0.04, mx - r * 0.15, my + r * 0.08);
      ctx.closePath();
      ctx.fillStyle = "rgba(255,255,255,0.85)";
      ctx.fill();
    } else if (kind === "nibble") {
      // Four upper teeth opening and closing (Swift chomp shape, 4 teeth).
      var chomp = reduceMotion ? 0.15 : Math.abs(Math.sin(t * 11)) * 0.75 + 0.15;
      var w = r * (0.34 + chomp * 0.16);
      var h = r * (0.06 + chomp * 0.3);
      var teeth = 4, step = (w * 2) / teeth;
      ctx.beginPath();
      ctx.moveTo(mx - w, my);
      for (var i = 0; i < teeth; i++) {
        ctx.lineTo(mx - w + step * (i + 0.5), my - r * 0.07);
        ctx.lineTo(mx - w + step * (i + 1), my);
      }
      ctx.quadraticCurveTo(mx, my + h * 2, mx - w, my);
      ctx.closePath();
      ctx.fillStyle = "rgba(255,255,255,0.88)";
      ctx.fill();
    } else if (kind === "smallO") {
      // Grabbed: a little o, rounder as speed rises (Windows has no velocity here; hold 0.12R).
      var s = r * 0.12;
      ctx.beginPath();
      ctx.ellipse(mx, my + r * 0.05, s * 0.85, s, 0, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255,255,255,0.85)";
      ctx.fill();
    } else if (kind === "wave") {
      // Dizzy: a four-wave wavy mouth (Swift zigzag, ±0.10R).
      ctx.beginPath();
      ctx.moveTo(mx - r * 0.24, my);
      for (var i = 1; i <= 4; i++) {
        var up = i % 2 === 0 ? -1 : 1;
        ctx.quadraticCurveTo(mx - r * 0.30 + r * 0.12 * i, my + up * r * 0.10, mx - r * 0.24 + r * 0.12 * i, my);
      }
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth = 1.2;
      ctx.lineCap = "round";
      ctx.stroke();
    } else if (kind === "puddleLine") {
      ctx.fillStyle = "rgba(255,255,255,0.5)";
      ctx.fillRect(mx - r * 0.16, my + r * 0.02, r * 0.32, 1.1);
    } else if (kind === "dot") {
      // Sleeping: a small round mouth slowly opening and closing.
      var breathe = reduceMotion ? 1 : 1 + 0.5 * Math.sin(t * 1.1);
      ctx.beginPath();
      ctx.ellipse(mx, my + r * 0.05, r * 0.07, r * 0.07 * breathe, 0, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255,255,255,0.8)";
      ctx.fill();
    } else if (kind === "guilty") {
      // Whistling innocently, off to one side (Swift: ellipse at +0.20R, 0.04R).
      ctx.beginPath();
      ctx.ellipse(mx + r * 0.20, my + r * 0.04, r * 0.07, r * 0.08, 0, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255,255,255,0.8)";
      ctx.fill();
    } else if (kind === "press") {
      // Working: a lightly pressed thin line.
      ctx.beginPath();
      ctx.moveTo(mx - r * 0.13, my);
      ctx.quadraticCurveTo(mx, my + r * 0.02, mx + r * 0.13, my);
      ctx.strokeStyle = "rgba(255,255,255,0.18)";
      ctx.lineWidth = 1.2;
      ctx.lineCap = "round";
      ctx.stroke();
    } else if (kind === "speaking") {
      // Speaking: smile arc ↔ open mouth, 0.19R wide / 0.16R high; closed under reduced motion.
      var open = reduceMotion ? 0 : 0.5 + 0.5 * Math.sin(t * 6.5);
      if (open < 0.5) {
        var k = open / 0.5;
        ctx.beginPath();
        ctx.moveTo(mx - r * 0.19, my);
        ctx.quadraticCurveTo(mx, my + r * 0.16 * (1 - k), mx + r * 0.19, my);
        ctx.strokeStyle = "rgba(255,255,255,0.12)";
        ctx.lineWidth = 1.2;
        ctx.lineCap = "round";
        ctx.stroke();
      } else {
        var k2 = (open - 0.5) / 0.5;
        ctx.beginPath();
        ctx.ellipse(mx, my + r * 0.04, r * 0.19 * k2, r * 0.16 * k2, 0, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(255,255,255,0.85)";
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
  }

  // Sleeping Z: canvas-drawn right-angle polyline, no font (Swift zCycle). Two slots take turns.
  function drawSleepZ(ox, oy, r, t) {
    if (reduceMotion) return;
    var life = 2.2, period = 3.0, spacing = 1.5;
    for (var slot = 0; slot < 2; slot++) {
      var phase = slot * spacing;
      var age = ((t - phase) % period + period) % period;
      if (age >= life) continue;
      var left = life - age;
      var sx = ox + r * 0.7 + (5 / 3) * (Math.cos(left * 3) - Math.cos(life * 3));
      var sy = oy - r * 0.8 - 11 * age;
      var s = 2 + age * 1.1;
      var alpha = Math.min(1, left / 0.12) * 0.55;
      ctx.globalAlpha = alpha;
      ctx.beginPath();
      ctx.moveTo(sx - s, sy - s);
      ctx.lineTo(sx + s, sy - s);
      ctx.lineTo(sx - s, sy + s);
      ctx.lineTo(sx + s, sy + s);
      ctx.strokeStyle = INK;
      ctx.lineWidth = 1.4;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.stroke();
      ctx.globalAlpha = 1;
    }
  }
