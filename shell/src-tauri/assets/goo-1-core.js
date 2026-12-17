
// 180×180 pt transparent goo window. The canvas backing store is scaled by devicePixelRatio
// (capped at 3) so the blob does not go soft; geometry is written in CSS points, never in
// backing-store pixels.
var W = 180, H = 180;
var canvas = document.getElementById("goo");
var ctx = canvas.getContext("2d");

function syncBacking() {
  var dpr = Math.min(window.devicePixelRatio || 1, 3);
  var bw = Math.round(W * dpr), bh = Math.round(H * dpr);
  if (canvas.width !== bw || canvas.height !== bh) {
    canvas.width = bw;
    canvas.height = bh;
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return dpr;
}
var dpr = syncBacking();

// BRIEF §2: ink #111112, paper white #fbfbfa; the wet highlight is white at alpha 0.62.
// Contact shadow is the only shadow in the scene: black alpha 0.14, R*0.85 × 5.
var INK = "#111112";
var GLOSS = "rgba(255, 255, 255, 0.62)";
var SHADOW = "rgba(0, 0, 0, 0.14)";
var EYE_WHITE = "#fbfbfa";
// Recording indicator: lit dot beside the body while capture is on (bridge-driven).
var REC_DOT = "#b53a2c";

var C = { x: 90, y: 88 };
var R = 44;
