/**
 * useHandTracker -- the camera and MediaPipe's HandLandmarker, for the Sign
 * panel. Everything here runs in this browser: the video never leaves it.
 *
 *   start()  asks for the camera (only now: the "Turn camera on" press),
 *            and, at the same time, loads the hand model. status becomes
 *            'live' as soon as the first video frame is ready (the zoom
 *            starts then), even if the model is still downloading.
 *   loop     once both are ready: on every NEW video frame, find the hand,
 *            draw it (drawHand.js) and hand it to onFrame(hand, aspect, now).
 *   stop()   stops every camera track, the loop and the model.
 *
 * Cancellation: start() awaits two slow things (the permission prompt and a
 * ~7.8 MB model). If stop() runs meanwhile, the token it was given is
 * marked cancelled, and whatever arrives late is shut down at once instead
 * of being kept: a camera opened after the panel closed is stopped, never
 * left running. MediaPipe's own model download cannot be aborted; its
 * result is closed when it lands.
 *
 * status: 'off' | 'starting' | 'live' | 'blocked' | 'nocamera' | 'modelFailed'
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  HAND_DELEGATE, HAND_MODEL_URL, MEDIAPIPE_WASM_URL, SIGN_CAMERA_HEIGHT, SIGN_CAMERA_WIDTH,
} from '../config.js';
import { drawHand } from './drawHand.js';

/** Load MediaPipe only when the camera is turned on: it is a large library. */
async function createLandmarker() {
  const { FilesetResolver, HandLandmarker } = await import('@mediapipe/tasks-vision');
  const fileset = await FilesetResolver.forVisionTasks(MEDIAPIPE_WASM_URL);
  return HandLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: HAND_MODEL_URL, delegate: HAND_DELEGATE },
    runningMode: 'VIDEO',
    numHands: 1,
  });
}

/** getUserMedia's error -> our status. */
function cameraError(err) {
  if (err && (err.name === 'NotAllowedError' || err.name === 'SecurityError')) return 'blocked';
  return 'nocamera'; // NotFoundError, OverconstrainedError, NotReadableError, no mediaDevices
}

export default function useHandTracker({ videoRef, canvasRef, onFrame }) {
  const [status, setStatus] = useState('off');
  const [modelReady, setModelReady] = useState(false);
  const run = useRef(null); // { cancelled, stream, landmarker, raf }
  const onFrameRef = useRef(onFrame);
  useEffect(() => { onFrameRef.current = onFrame; });

  const stop = useCallback(() => {
    const r = run.current;
    run.current = null;
    if (r) {
      r.cancelled = true;
      cancelAnimationFrame(r.raf);
      r.stream?.getTracks().forEach((t) => t.stop());
      r.landmarker?.close();
    }
    if (videoRef.current) videoRef.current.srcObject = null;
    if (canvasRef.current) drawHand(canvasRef.current, null, 0, 0);
    setStatus('off');
    setModelReady(false);
  }, [videoRef, canvasRef]);

  // One step of the loop: only a NEW video frame is worth a detection.
  const loop = useCallback((r) => {
    let lastTime = -1;
    const tick = () => {
      if (r.cancelled) return;
      const video = videoRef.current;
      if (video && video.readyState >= 2 && video.currentTime !== lastTime) {
        lastTime = video.currentTime;
        const now = performance.now();
        let hand = null;
        try {
          hand = r.landmarker.detectForVideo(video, now).landmarks?.[0] ?? null;
        } catch (err) {
          // One bad frame must not end the loop: count it as "no hand".
          console.warn('[useHandTracker] detection failed on a frame:', err);
        }
        if (canvasRef.current) drawHand(canvasRef.current, hand, video.videoWidth, video.videoHeight);
        onFrameRef.current?.(hand, video.videoWidth / video.videoHeight, now);
      }
      r.raf = requestAnimationFrame(tick);
    };
    r.raf = requestAnimationFrame(tick);
  }, [videoRef, canvasRef]);

  const start = useCallback(async () => {
    if (run.current) return;
    const r = { cancelled: false, stream: null, landmarker: null, raf: 0 };
    run.current = r;
    setStatus('starting');

    // The model loads while the permission prompt is open.
    const model = createLandmarker().then(
      (lm) => { if (r.cancelled) { lm.close(); return null; } r.landmarker = lm; return lm; },
      () => null,
    );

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

    const lm = await model;
    if (r.cancelled) return;
    if (!lm) {
      stop();
      setStatus('modelFailed');
      return;
    }
    setModelReady(true);
    loop(r);
  }, [videoRef, loop, stop]);

  // Leaving the page (or the panel unmounting) stops the camera.
  useEffect(() => () => {
    const r = run.current;
    if (!r) return;
    r.cancelled = true;
    cancelAnimationFrame(r.raf);
    r.stream?.getTracks().forEach((t) => t.stop());
    r.landmarker?.close();
    run.current = null;
  }, []);

  return { status, modelReady, start, stop };
}
