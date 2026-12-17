  // ---- The soft ring: physics, skin, and the strands that hold it on an edge ----

  // One point's place on the outline: the ellipse the state asks for, before any pushing.
  function targetPoint(i, ox, oy, sx, sy) {
    var a = i / GOO_N * Math.PI * 2;
    var dx = Math.cos(a), dy = Math.sin(a);
    // The edge presses in. A hard clamp at the seam left a crease that read as a beak, because the
    // neighbours on the ellipse were never pushed; offsetting the target by -cos(a) flattens the
    // left of the outline smoothly and leaves no corner.
    var push = (attachMix > 0.005 && dx < 0) ? (-dx) * R * 0.16 * attachMix : 0;
    // The Mac body is a bun, not a circle: the shoulders sit at 0.94 of the waist and the hem spreads
    // wider than the middle. `dy` is -1 at the top and +1 at the bottom, so one term narrows the crown
    // and widens the hem on both sides at once.
    var bell = 1 + 0.06 * dy;
    return { x: ox + dx * R * sx * bell + push, y: oy + dy * R * sy };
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

  // Pressed against a window the body is not three whips hanging in mid-air. It goes soft, spreads
  // wider than it is tall, sinks down, and what actually touches the frame is a short squashed foot
  // that melts onto the edge — the "puddle on the glass" read, not limbs reaching for something.
  // `attachDir` is which way the held window lies: +1 the edge is on this canvas's right side (the goo
  // sits to the left of the window), -1 the mirror. It is pushed from goo.rs on every stick.
  var GRIP_OFF = [-0.42, 0, 0.42];
  function drawGrip(t, ox, oy, mix) {
    if (mix < 0.01) return;
    var dir = (typeof attachDir === "number" && attachDir < 0) ? -1 : 1;
    var edge = dir > 0 ? W - 1.5 : 1.5;
    for (var i = 0; i < 3; i++) {
      var off = GRIP_OFF[i];
      // Root on the skin itself, so the foot comes out of the body it belongs to wherever the spread
      // ring has been pushed this frame.
      var ang = (dir > 0 ? 0 : Math.PI) + off * 0.85;
      var ri = Math.round((ang / (Math.PI * 2)) * GOO_N) % GOO_N;
      if (ri < 0) ri += GOO_N;
      var rootX = ring[ri].x;
      var rootY = ring[ri].y + off * R * 0.10;
      // Never longer than a fifth of the body: a pressed toe, clipped by the frame if the skin has
      // already spread onto the edge (in which case it is a few pixels and reads as a bulge).
      var reach = Math.min(Math.abs(edge - rootX), R * 0.10);
      var toe = rootX + dir * reach;
      var w0 = R * 0.115;
      var w1 = R * 0.085;
      var bow = (reduceMotion ? 0 : Math.sin(t * 1.6 + i * 2.1)) * 0.8;
      ctx.save();
      ctx.globalAlpha = mix;
      ctx.fillStyle = INK;
      ctx.beginPath();
      ctx.moveTo(rootX, rootY - w0);
      ctx.quadraticCurveTo(rootX + dir * reach * 0.58, rootY - w0 * 0.70 + bow, toe, rootY - w1);
      ctx.lineTo(toe, rootY + w1);
      ctx.quadraticCurveTo(rootX + dir * reach * 0.58, rootY + w0 * 0.70 + bow, rootX, rootY + w0);
      ctx.closePath();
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
