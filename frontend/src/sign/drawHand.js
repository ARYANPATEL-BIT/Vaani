/**
 * drawHand.js -- draws the tracked hands over the video: cream bones, cream
 * joints, red fingertips. Called by useHandTracker.js once per video frame,
 * with one hand (My signs, Teach) or up to two (ISL mode).
 *
 * The video is shown with object-fit: cover, so the browser scales it to
 * fill the box and crops the overflow. MediaPipe's x and y are fractions of
 * the FULL video frame, so we redo the same cover arithmetic to find where
 * a landmark lands in the box. The canvas is mirrored by CSS exactly like
 * the video, so we draw in the video's own (unmirrored) direction.
 */

import { fitCanvas } from '../landing/canvasSize.js';
import { CAM_COLORS } from './signContent.js';

// The 21-point hand's bones (MediaPipe's fixed layout): thumb, index,
// middle, ring, pinky, and the palm's edges.
const BONES = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [9, 10], [10, 11], [11, 12],
  [13, 14], [14, 15], [15, 16],
  [0, 17], [17, 18], [18, 19], [19, 20],
  [5, 9], [9, 13], [13, 17],
];
const TIPS = new Set([4, 8, 12, 16, 20]);

/**
 * @param {HTMLCanvasElement} canvas
 * @param {{x:number,y:number}[][]} hands - each 21 landmarks; [] just clears
 * @param {number} videoW, videoH - the video's own size (videoWidth/videoHeight)
 */
export function drawHands(canvas, hands, videoW, videoH) {
  const fit = fitCanvas(canvas, 2);
  if (!fit) return;
  const { g: ctx, w, h } = fit;
  ctx.clearRect(0, 0, w, h);
  if (!videoW || !videoH) return;
  for (const hand of hands) drawOne(ctx, hand, w, h, videoW, videoH);
}

function drawOne(ctx, hand, w, h, videoW, videoH) {
  // object-fit: cover -- the larger of the two scales, centred.
  const scale = Math.max(w / videoW, h / videoH);
  const offX = (w - videoW * scale) / 2;
  const offY = (h - videoH * scale) / 2;
  const px = (p) => [offX + p.x * videoW * scale, offY + p.y * videoH * scale];
  const unit = Math.max(2, Math.min(w, h) / 160); // line and dot size follow the box

  ctx.lineCap = 'round';
  ctx.strokeStyle = CAM_COLORS.line;
  ctx.lineWidth = unit;
  ctx.beginPath();
  for (const [a, b] of BONES) {
    const [ax, ay] = px(hand[a]);
    const [bx, by] = px(hand[b]);
    ctx.moveTo(ax, ay);
    ctx.lineTo(bx, by);
  }
  ctx.stroke();

  hand.forEach((p, i) => {
    const [x, y] = px(p);
    ctx.fillStyle = TIPS.has(i) ? CAM_COLORS.tip : CAM_COLORS.joint;
    ctx.beginPath();
    ctx.arc(x, y, TIPS.has(i) ? unit * 2.6 : unit * 1.6, 0, Math.PI * 2);
    ctx.fill();
  });
}
