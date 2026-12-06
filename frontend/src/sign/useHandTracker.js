/**
 * useHandTracker -- the camera and MediaPipe, for the Sign panel. Everything
 * here runs in this browser: the video never leaves it.
 *
 * Two MediaPipe models, one per kind of input, each loaded the first time
 * it is needed and then kept until the camera stops:
 *   'holistic'  HolisticLandmarker: body + both hands (ISL mode). Its result
 *               goes to onHolistic(result, aspect, now).
 *   'hand'      HandLandmarker: one hand (My signs and Teach). The hand goes
 *               to onFrame(hand, aspect, now), as before ISL mode existed.
 * `kind` says which one runs. Only that one runs on each frame: running
 * both would halve the frame rate for nothing.
 *
 *   start()  asks for the camera (only now: the "Turn camera on" press),
 *            and, at the same time, loads the current kind's model. status
 *            becomes 'live' as soon as the first video frame is ready (the
 *            zoom starts then), even if the model is still downloading.
 *   loop     on every NEW video frame, if the current kind's model is
 *            loaded: detect, draw the hands (drawHand.js), call back.
 *   stop()   stops every camera track, the loop and both models.
 *
 * Cancellation: start() awaits two slow things (the permission prompt and a
 * model download). If stop() runs meanwhile, the run's token is marked
 * cancelled, and whatever arrives late is shut down at once instead of
 * being kept: a camera opened after the panel closed is stopped, a model
 * that lands after it is closed. MediaPipe's own download cannot be aborted.
 *
 * status: 'off' | 'starting' | 'live' | 'blocked' | 'nocamera' | 'modelFailed'
 * error:  with 'modelFailed', the reason as one line of text (modelError.js);
 *         the full error goes to the console, prefixed [sign].
 *
 * Files: the wasm and both models come from this app's own public/mediapipe/
 * (config.js, scripts/fetch-mediapipe.mjs). A GPU delegate that fails to
 * start falls back to CPU.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  HAND_DELEGATE, HAND_MODEL_URL, HOLISTIC_DELEGATE, HOLISTIC_MODEL_URL, MEDIAPIPE_WASM_URL,
  SIGN_CAMERA_HEIGHT, SIGN_CAMERA_WIDTH, SIGN_DETECT_FAIL_FRAMES,
} from '../config.js';
import { drawHands } from './drawHand.js';
import { errorText, fileProblem } from './modelError.js';

const MODELS = {
  holistic: { url: HOLISTIC_MODEL_URL, delegate: HOLISTIC_DELEGATE },
  hand: { url: HAND_MODEL_URL, delegate: HAND_DELEGATE },
};

/** Throws a readable error unless `url` is really there (modelError.js). */
async function need(url) {
  const res = await fetch(url, { method: 'HEAD' });
  const problem = fileProblem(url, res.status, res.headers.get('content-type'));
  if (problem) throw new Error(problem);
}

function build(vision, fileset, kind, delegate) {
  const baseOptions = { modelAssetPath: MODELS[kind].url, delegate };
  if (kind === 'holistic') {
    return vision.HolisticLandmarker.createFromOptions(fileset, { baseOptions, runningMode: 'VIDEO' });
  }
  return vision.HandLandmarker.createFromOptions(fileset, { baseOptions, runningMode: 'VIDEO', numHands: 1 });
}

/** Load MediaPipe only when a model is first needed: it is a large library. */
async function createLandmarker(kind) {
  const vision = await import('@mediapipe/tasks-vision');
  // The wasm's two files, as MediaPipe itself names them, and the model:
  // all from public/mediapipe/ (config.js). Checked first, so a missing
  // file says "missing" instead of MediaPipe failing to read HTML.
  const fileset = await vision.FilesetResolver.forVisionTasks(MEDIAPIPE_WASM_URL);
  await Promise.all([need(fileset.wasmLoaderPath), need(fileset.wasmBinaryPath), need(MODELS[kind].url)]);
  const { delegate } = MODELS[kind];
  try {
    return await build(vision, fileset, kind, delegate);
  } catch (err) {
    // A GPU start can fail where WebGL is off or the driver is blocklisted;
    // the CPU always works, only slower. A CPU failure is the real error.
    if (delegate === 'CPU') throw err;
    console.warn(`[sign] the ${kind} model failed on ${delegate}, trying CPU:`, err);
    return build(vision, fileset, kind, 'CPU');
  }
}

/** getUserMedia's error -> our status. */
function cameraError(err) {
  if (err && (err.name === 'NotAllowedError' || err.name === 'SecurityError')) return 'blocked';
  return 'nocamera'; // NotFoundError, OverconstrainedError, NotReadableError, no mediaDevices
}

/** One frame through one model -> [hands to draw, what the callback gets]. */
function detect(kind, landmarker, video, now) {
  const result = landmarker.detectForVideo(video, now);
  if (kind === 'holistic') {
    const hands = [result.leftHandLandmarks?.[0], result.rightHandLandmarks?.[0]].filter(Boolean);
    return [hands, result];
  }
  const hand = result.landmarks?.[0] ?? null;
  return [hand ? [hand] : [], hand];
}

export default function useHandTracker({ videoRef, canvasRef, kind, onFrame, onHolistic }) {
  const [status, setStatus] = useState('off');
  const [modelReady, setModelReady] = useState(false);
  const [error, setError] = useState(null); // why the model failed, as text
  const run = useRef(null); // { cancelled, stream, raf, models: {}, loading: {} }
  // Refs: the loop runs outside React and must see the latest values.
  const latest = useRef({ kind, onFrame, onHolistic });
  useEffect(() => { latest.current = { kind, onFrame, onHolistic }; });

  const stop = useCallback(() => {
    const r = run.current;
    run.current = null;
    if (r) {
      r.cancelled = true;
      cancelAnimationFrame(r.raf);
      r.stream?.getTracks().forEach((t) => t.stop());
      Object.values(r.models).forEach((m) => m.close());
    }
    if (videoRef.current) videoRef.current.srcObject = null;
    if (canvasRef.current) drawHands(canvasRef.current, [], 0, 0);
    setStatus('off');
    setModelReady(false);
  }, [videoRef, canvasRef]);

  // MediaPipe cannot work here: stop, and show why.
  const fail = useCallback((what, err) => {
    // The whole error to the console; its text to the panel.
    console.error(`[sign] ${what}:`, err);
    stop();
    setError(errorText(err));
    setStatus('modelFailed');
  }, [stop]);

  // Start loading `k`'s model unless it is loaded or loading already.
  const ensure = useCallback((r, k) => {
    if (r.models[k] || r.loading[k]) return;
    r.loading[k] = createLandmarker(k).then(
      (lm) => {
        if (r.cancelled) { lm.close(); return; }
        r.models[k] = lm;
        if (latest.current.kind === k) setModelReady(true);
      },
      (err) => { if (!r.cancelled) fail(`the ${k} model did not load`, err); },
    );
  }, [fail]);

  // The mode changed while the camera is on: is its model here yet?
  useEffect(() => {
    const r = run.current;
    if (!r) return;
    setModelReady(Boolean(r.models[kind]));
    ensure(r, kind);
  }, [kind, ensure]);

  const loop = useCallback((r) => {
    let lastTime = -1;
    let failures = 0; // frames in a row whose detection threw
    const tick = () => {
      if (r.cancelled) return;
      const video = videoRef.current;
      const { kind: k, onFrame: handCb, onHolistic: holisticCb } = latest.current;
      const landmarker = r.models[k];
      if (landmarker && video && video.readyState >= 2 && video.currentTime !== lastTime) {
        lastTime = video.currentTime;
        const now = performance.now();
        let hands = [];
        let out = null;
        try {
          [hands, out] = detect(k, landmarker, video, now);
          failures = 0;
        } catch (err) {
          // One bad frame must not end the loop: count it as "nothing seen".
          // A long run of them is an error the user must see.
          failures += 1;
          if (failures === 1) console.warn('[sign] detection failed on a frame:', err);
          if (failures >= SIGN_DETECT_FAIL_FRAMES) {
            fail(`detection failed on ${failures} frames in a row`, err);
            return; // stop() has run: no next frame
          }
        }
        if (canvasRef.current) drawHands(canvasRef.current, hands, video.videoWidth, video.videoHeight);
        const aspect = video.videoWidth / video.videoHeight;
        if (k === 'holistic') { if (out) holisticCb?.(out, aspect, now); } else handCb?.(out, aspect, now);
      }
      r.raf = requestAnimationFrame(tick);
    };
    r.raf = requestAnimationFrame(tick);
  }, [videoRef, canvasRef, fail]);

  const start = useCallback(async () => {
    if (run.current) return;
    const r = { cancelled: false, stream: null, raf: 0, models: {}, loading: {} };
    run.current = r;
    setError(null);
    setStatus('starting');
    ensure(r, latest.current.kind); // the model loads while the permission prompt is open

    try {
      r.stream = await navigator.mediaDevices.getUserMedia({
        video: { width: SIGN_CAMERA_WIDTH, height: SIGN_CAMERA_HEIGHT, facingMode: 'user' },
        audio: false,
      });
    } catch (err) {
      if (r.cancelled) return;
      run.current = null;
      setStatus(cameraError(err));
      return;
    }
    if (r.cancelled) { r.stream.getTracks().forEach((t) => t.stop()); return; }

    const video = videoRef.current;
    video.srcObject = r.stream;
    // 'loadeddata': the first frame can be drawn. Only then may the zoom start.
    if (video.readyState < 2) {
      await new Promise((resolve) => video.addEventListener('loadeddata', resolve, { once: true }));
    }
    await video.play().catch(() => {}); // muted + playsInline: allowed without a gesture
    if (r.cancelled) return;
    setStatus('live');
    loop(r); // detects nothing until the model has landed (r.models)
  }, [videoRef, ensure, loop]);

  // Leaving the page (or the panel unmounting) stops the camera.
  useEffect(() => () => {
    const r = run.current;
    if (!r) return;
    r.cancelled = true;
    cancelAnimationFrame(r.raf);
    r.stream?.getTracks().forEach((t) => t.stop());
    Object.values(r.models).forEach((m) => m.close());
    run.current = null;
  }, []);

  return { status, modelReady, error, start, stop };
}
