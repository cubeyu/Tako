
  // The 180 px window; the canvas backing store is scaled by devicePixelRatio (up to 3x) so the blob does not go soft.
  var W = 180, H = 180;
  var canvas = document.getElementById("goo");
  var ctx = canvas.getContext("2d");
  var dpr = Math.min(window.devicePixelRatio || 1, 3);
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  // GooDrawing.swift: ink = srgb(0.055, 0.055, 0.06) ≈ #0E0E0F; the wet highlight is white at alpha ≈ 0.62.
  var INK = "rgb(14, 14, 15)";
  var GLOSS = "rgba(255, 255, 255, 0.62)";
  var SHADOW = "rgba(0, 0, 0, 0.14)";
  var EYE_WHITE = "#f4f4f5";
  // Recording indicator: the lit dot beside the body while capture is on (see `recording` state).
  var REC_DOT = "#E5484D";

  var C = { x: 90, y: 88 };
  var R = 44;
