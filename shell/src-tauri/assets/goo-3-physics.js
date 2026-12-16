  // ---- The soft ring: physics, skin, and the strands that hold it on an edge ----

  // One point's place on the outline: the ellipse the state asks for, before any pushing.
  function targetPoint(i, ox, oy, sx, sy) {
    var a = i / GOO_N * Math.PI * 2;
    var dx = Math.cos(a), dy = Math.sin(a);
    // The edge presses in. A hard clamp at the seam left a crease that read as a beak, because the
    // neighbours on the ellipse were never pushed; offsetting the target by -cos(a) flattens the
    // left of the outline smoothly and leaves no corner.
    var push = (attachMix > 0.005 && dx < 0) ? (-dx) * R * 0.13 * attachMix : 0;
    return { x: ox + dx * R * sx + push, y: oy + dy * R * sy };
  }

  // GooPhysics.step: each point is pulled toward its place (k=300), pushed away from the chord between
  // its neighbours (k=60) so the outline stays round, and damped against the body's own motion (11).
  // Then the skin holds it no further than 0.62R from that place, the floor stops it, and while it is
  // held on an edge nothing may cross back into the window.
  function stepRing(t, dt, ox, oy, sx, sy) {
    var edge = -9999;   // the seam is handled by targetPoint's offset, not by a clamp
    var floorY = oy + R * sy * 1.30;
    var tremble = (current === "thinking" && !reduceMotion) ? 26 : 0;
    var next = [];
    for (var i = 0; i < GOO_N; i++) {
      var a = ring[(i + GOO_N - 1) % GOO_N], b = ring[(i + 1) % GOO_N];
      var place = targetPoint(i, ox, oy, sx, sy);
      var fx = (place.x - ring[i].x) * 300 + ((a.x + b.x) - ring[i].x * 2) * 60 - (ringV[i].x - bodyV.x) * 11;
      var fy = (place.y - ring[i].y) * 300 + ((a.y + b.y) - ring[i].y * 2) * 60 - (ringV[i].y - bodyV.y) * 11;
      if (tremble > 0) {
        var ta = i / GOO_N * Math.PI * 2;
        fx += Math.cos(ta) * tremble * Math.sin(t * 40 + i);
        fy += Math.sin(ta) * tremble * Math.sin(t * 40 + i);
      }
      next.push({ x: ringV[i].x + fx * dt, y: ringV[i].y + fy * dt });
    }
    var limit = R * 0.62;
    for (var j = 0; j < GOO_N; j++) {
      ringV[j] = next[j];
      ring[j].x += ringV[j].x * dt;
      ring[j].y += ringV[j].y * dt;

      // However hard the hit, the skin never comes away from the body it wraps.
      var home = targetPoint(j, ox, oy, sx, sy);
      var ax = ring[j].x - home.x, ay = ring[j].y - home.y;
      var away = Math.hypot(ax, ay) || 1;
      if (away > limit) {
        ring[j].x = home.x + ax / away * limit;
        ring[j].y = home.y + ay / away * limit;
        ringV[j].x *= 0.5;
        ringV[j].y *= 0.5;
      }
      if (ring[j].y > floorY) { ring[j].y = floorY; ringV[j].y = Math.min(0, ringV[j].y); }
      if (ring[j].x < edge + 1) { ring[j].x = edge + 1; ringV[j].x = Math.max(0, ringV[j].x); }
    }
  }

  // Two passes of 0.25 / 0.5 / 0.25 (GooDrawing.smoothed): the 28 raw points are too angular to be a
  // skin, and this is cheaper and steadier than raising the count.
  function smoothedRing() {
    var out = ring.map(function (p) { return { x: p.x, y: p.y }; });
    for (var pass = 0; pass < 2; pass++) {
      var src = out.map(function (p) { return { x: p.x, y: p.y }; });
      for (var i = 0; i < out.length; i++) {
        var a = src[(i + out.length - 1) % out.length], b = src[i], c = src[(i + 1) % out.length];
        out[i].x = a.x * 0.25 + b.x * 0.5 + c.x * 0.25;
        out[i].y = a.y * 0.25 + b.y * 0.5 + c.y * 0.25;
      }
    }
    return out;
  }

  // Catmull-Rom through the points, converted to cubic segments (control points p1+(p2-p0)/6 and
  // p2-(p3-p1)/6). A closed loop, so the first and last segments join without a seam.
  function skinPath(pts) {
    var n = pts.length;
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (var i = 0; i < n; i++) {
      var p0 = pts[(i - 1 + n) % n], p1 = pts[i], p2 = pts[(i + 1) % n], p3 = pts[(i + 2) % n];
      ctx.bezierCurveTo(
        p1.x + (p2.x - p0.x) / 6, p1.y + (p2.y - p0.y) / 6,
        p2.x - (p3.x - p1.x) / 6, p2.y - (p3.y - p1.y) / 6,
        p2.x, p2.y
      );
    }
    ctx.closePath();
  }

  // The three strands that hold it on an edge (GooPhysics.updateStrands): bearings -0.42 / 0 / +0.42 of
  // the body's own height, each a beat out of phase, each narrowing as it stretches. This is the shape
  // the Mac app shows the moment it takes hold of a window; without it the body just sits there.
  var GRIP_OFF = [-0.42, 0, 0.42];
  function drawGrip(t, ox, oy, mix) {
    if (mix < 0.01) return;
    var edge = 2;
    for (var i = 0; i < 3; i++) {
      var off = GRIP_OFF[i];
      var anchorY = oy + off * R * 0.80 + (reduceMotion ? 0 : Math.sin(t * 0.8 + i * 2) * 1.2);
      anchorY = Math.max(10, Math.min(H - 10, anchorY));
      // Root on the skin itself, not on the state's ideal ellipse: the strand must come out of the
      // body it belongs to, wherever the ring has been pushed to this frame.
      var ang = Math.PI + off * 0.85;
      var ri = Math.round((ang / (Math.PI * 2)) * GOO_N) % GOO_N;
      if (ri < 0) ri += GOO_N;
      var rootX = ring[ri].x;
      var rootY = ring[ri].y;
      var len = Math.hypot(rootX - edge, rootY - anchorY) || 1;
      // Taper: cord-thin the whole way. GooPhysics uses radius*0.32*(22/max(22,length)); at this body
      // size and this short a reach that reads as a limb, so the base is much lower.
      var neck = Math.max(1.6, Math.min(R * 0.055, R * 0.20 * (22 / Math.max(22, len))));
      var bow = (reduceMotion ? 0 : Math.sin(t * 1.4 + i * 1.9)) * 4.5 + 7.0;
      var dir = (i === 1) ? -1 : 1;
      // One cubic from the skin to the edge, sampled so the shaft can taper along it.
      var c1x = rootX + (edge - rootX) * 0.30, c1y = rootY + (anchorY - rootY) * 0.06 + bow * dir;
      var c2x = rootX + (edge - rootX) * 0.72, c2y = anchorY + bow * 0.45 * dir;
      var N = 14, pts = [], ws = [];
      for (var s = 0; s <= N; s++) {
        var u = s / N, iu = 1 - u;
        pts.push({
          x: iu * iu * iu * rootX + 3 * iu * iu * u * c1x + 3 * iu * u * u * c2x + u * u * u * edge,
          y: iu * iu * iu * rootY + 3 * iu * iu * u * c1y + 3 * iu * u * u * c2y + u * u * u * anchorY
        });
        ws.push(R * 0.075 * Math.pow(1 - u, 1.35) + neck * 0.85);
      }
      ctx.save();
      ctx.globalAlpha = mix;
      ctx.fillStyle = INK;
      ribbon(pts, ws);
      // The pad that actually grips: a small flat foot pressed on the edge, not a ball on a string.
      ctx.beginPath();
      ctx.ellipse(edge + neck * 0.7, anchorY, neck * 0.80, neck * 1.45, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }

  // A tapered shaft through a centre line: offsets each sample by its own half-width, normal to the
  // local direction. Used by the strands; the legs and reaching arm keep their own wider profiles.
  function ribbon(pts, ws) {
    var n = pts.length, left = [], right = [];
    for (var i = 0; i < n; i++) {
      var p = pts[i];
      var prev = pts[Math.max(0, i - 1)], next = pts[Math.min(n - 1, i + 1)];
      var dx = next.x - prev.x, dy = next.y - prev.y;
      var l = Math.hypot(dx, dy) || 1;
      var nx = -dy / l, ny = dx / l;
      left.push({ x: p.x + nx * ws[i], y: p.y + ny * ws[i] });
      right.push({ x: p.x - nx * ws[i], y: p.y - ny * ws[i] });
    }
    ctx.beginPath();
    ctx.moveTo(left[0].x, left[0].y);
    for (var j = 1; j < n; j++) ctx.lineTo(left[j].x, left[j].y);
    for (var k = n - 1; k >= 0; k--) ctx.lineTo(right[k].x, right[k].y);
    ctx.closePath();
    ctx.fill();
  }
