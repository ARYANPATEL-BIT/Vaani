/**
 * SignPanel -- the Sign panel on /talk. It takes the place of the left main
 * column while the footer's "Sign · on" is pressed (StudioPage.jsx).
 *
 * Two layers share ONE grid cell (CSS grid, so they overlap without
 * position: absolute):
 *   the off layer   headline "Sign.", the TV, the three steps (an <ol>),
 *                   Turn camera on, and one small line under it (or the
 *                   blocked / no camera / model failed words)
 *   the camera box  SignCamera: hidden until the first video frame is ready
 * and under both, the "dock": the Caption strip (ISL and My signs, with
 * "Supported signs" under it in ISL) or the word pills (Teach). The dock exists only while the camera is live and the zoom has
 * finished, so with the camera off the TV and the steps get its space.
 * When it appears it grows in over 0.3 s (sign.css .sg-dock), which shrinks
 * the camera box smoothly instead of in one jump.
 *
 * The zoom (zoom.js), when the camera goes live: the camera box is shown at
 * its full size, then, before the browser paints, it is made to look as if
 * it were the TV's screen and animated out to full size (FLIP). The off
 * layer stays during the zoom so the TV can grow and fade with it.
 * Closing (`closing` from the page) plays it backwards, THEN stops the
 * camera and calls onClosed. Under reduced motion both are a plain cut.
 *
 * onLive is called once each time the camera goes live: the page then opens
 * the conversation session if none is open (talk/signSession.js).
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Hand } from 'lucide-react';
import { SIGN_ZOOM_EASE, SIGN_ZOOM_MS } from '../config.js';
import useReducedMotion from '../landing/useReducedMotion.js';
import useHandTracker from './useHandTracker.js';
import useSigns from './useSigns.js';
import useIsl from './useIsl.js';
import { zoom } from './zoom.js';
import { SIGN } from './signContent.js';
import SignTv from './SignTv.jsx';
import SignCamera from './SignCamera.jsx';
import SignGuess from './SignGuess.jsx';
import SignTeach from './SignTeach.jsx';
import SignWords from './SignWords.jsx';
import SignCaption from './SignCaption.jsx';
import IslLower from './IslLower.jsx';
import IslSigns from './IslSigns.jsx';
import './sign.css';

// What the off layer says under the steps, per tracker status. `quiet`
// lines are the small muted note; the others are problems, read out (alert).
const OFF_WORDS = {
  off: { line: SIGN.offNote, button: SIGN.turnOn, quiet: true },
  starting: { line: SIGN.offNote, button: SIGN.starting, quiet: true },
  blocked: { line: SIGN.blocked, button: SIGN.tryAgain },
  nocamera: { line: SIGN.noCamera, button: null },
  modelFailed: { line: SIGN.modelFailed, button: SIGN.tryAgain },
};

export default function SignPanel({ me, writeIn, closing, onClosed, onLive, honestNote }) {
  const reducedMotion = useReducedMotion();
  const signs = useSigns(me);
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const camRef = useRef(null);
  const tvRef = useRef(null);
  const screenRef = useRef(null);
  const isl = useIsl({ active: signs.mode === 'isl', onWord: signs.addWord });
  // Every mode change goes through here, so ISL drops a half-made sign.
  const setMode = (m) => { isl.reset(); signs.setMode(m); };
  // ISL mode needs the body and both hands (Holistic); My signs and Teach
  // one hand (HandLandmarker), as they always have.
  const tracker = useHandTracker({
    videoRef, canvasRef, kind: signs.mode === 'isl' ? 'holistic' : 'hand',
    onFrame: signs.onFrame, onHolistic: isl.onHolistic,
  });
  const [zoomingIn, setZoomingIn] = useState(false);
  // Set when a close starts, so a zoom-in that finishes during the close
  // does not bring the dock in (it would resize the box mid-zoom-out).
  const closingRef = useRef(false);
  // The zoom-in's finished animations, still holding their last frame (the
  // TV grown and invisible) until the effect below drops them.
  const heldRef = useRef([]);

  const live = tracker.status === 'live';
  const showOff = !live || zoomingIn || closing;
  const words = Object.keys(signs.signs);

  const turnOn = () => {
    setZoomingIn(!reducedMotion);
    tracker.start();
  };

  // The camera just went live: tell the page (it opens the session). Only on
  // the change to live, not when onLive's identity changes, so a session that
  // ends while the camera stays on is not reopened behind the user's back.
  useEffect(() => {
    if (live) onLive();
  }, [live]); // eslint-disable-line react-hooks/exhaustive-deps -- once per camera start

  // Zoom in: runs in the commit where `live` first becomes true, before paint.
  const zoomedFor = useRef(false);
  useLayoutEffect(() => {
    if (!live) { zoomedFor.current = false; return; }
    if (zoomedFor.current || !zoomingIn || !camRef.current || !screenRef.current) return;
    zoomedFor.current = true;
    zoom({
      cam: camRef.current, screen: screenRef.current.getBoundingClientRect(), tv: tvRef.current,
      reverse: false, ms: SIGN_ZOOM_MS, easing: SIGN_ZOOM_EASE,
    }).then((anims) => {
      heldRef.current = anims;
      if (!closingRef.current) setZoomingIn(false);
    });
  }, [live, zoomingIn]);

  // Drop the zoom-in's held last frame. This runs in the commit where
  // zoomingIn turns false, and React removes the off layer (the TV) from the
  // page in that same commit, BEFORE layout effects run. Cancelling here, not
  // in zoom.js, is the point: cancelled earlier, the TV would show its own
  // CSS (full size, opaque) for the frame or two before this commit.
  // The camera box's own CSS is exactly its end frame, so it does not move.
  // While closing, zoomingIn stays true and the hold stays (the zoom out
  // plays over it), until the panel unmounts.
  useLayoutEffect(() => {
    if (zoomingIn) return;
    heldRef.current.forEach((a) => a.cancel());
    heldRef.current = [];
  }, [zoomingIn]);

  // Close: zoom out first (if the camera is live and motion is allowed),
  // then stop every camera track, then tell the page.
  const { stop } = tracker;
  useLayoutEffect(() => {
    if (!closing) return undefined;
    closingRef.current = true;
    let done = false;
    const finish = () => { if (!done) { done = true; stop(); onClosed(); } };
    if (live && !reducedMotion && camRef.current && screenRef.current) {
      zoom({
        cam: camRef.current, screen: screenRef.current.getBoundingClientRect(), tv: tvRef.current,
        reverse: true, ms: SIGN_ZOOM_MS, easing: SIGN_ZOOM_EASE,
      }).then(finish);
    } else {
      finish();
    }
    return finish; // unmounted mid-zoom: still stop the camera
  }, [closing]); // eslint-disable-line react-hooks/exhaustive-deps -- run once per close

  const off = OFF_WORDS[tracker.status] ?? OFF_WORDS.off;
  const teaching = signs.mode === 'teach';
  const islMode = signs.mode === 'isl';
  // The dock (caption or pills) only once the camera is live and arrived.
  const docked = live && !zoomingIn;

  return (
    <div className={`sg${closing ? ' sg-closing' : ''}`} style={{ '--sg-zoom-ms': `${SIGN_ZOOM_MS}ms` }}>
      <div className="sg-cell">
        {showOff && (
          <div className={`sg-off${live ? ' sg-off-leaving' : ''}`} aria-hidden={live || undefined}>
            <h1 className="tk-cd sg-headline">{SIGN.headline}<span className="tk-dot">.</span></h1>
            <div className="sg-off-row">
              <SignTv tvRef={tvRef} screenRef={screenRef} lit={tracker.status === 'starting'} />
              <div className="sg-off-side">
                {/* A real list, so a screen reader says "list, 3 items". The
                    "01" is drawn for the eye only: the list numbers itself. */}
                <ol className="sg-steps">
                  {SIGN.steps.map((s) => (
                    <li key={s.n} className="sg-step">
                      <span className="tk-cd sg-step-n" aria-hidden="true">{s.n}</span>
                      <span className="tk-cd sg-step-word">{s.word}</span>
                      <span className="sg-step-line">{s.line}</span>
                    </li>
                  ))}
                </ol>
                {off.button && (
                  <button type="button" className="tk-mono sg-turn-on" onClick={turnOn}
                    disabled={tracker.status === 'starting' || closing}>
                    <Hand size={18} strokeWidth={1.8} aria-hidden="true" />{off.button}
                  </button>
                )}
                <p className={off.quiet ? 'tk-mono sg-off-note' : 'sg-off-line'} role={off.quiet ? undefined : 'alert'}>
                  {off.line}
                  {tracker.status === 'modelFailed' && tracker.error && (
                    <span className="tk-mono sg-off-reason">{tracker.error}</span>
                  )}
                </p>
              </div>
            </div>
          </div>
        )}
        <SignCamera camRef={camRef} videoRef={videoRef} canvasRef={canvasRef} shown={live}
          zooming={zoomingIn} hasHand={signs.hasHand} modelReady={tracker.modelReady}
          capturing={signs.capture !== null} mode={signs.mode} onMode={setMode}
          taught={words.length} reducedMotion={reducedMotion}>
          {islMode && <IslLower isl={isl} modelReady={tracker.modelReady} onMySigns={() => setMode('sign')} />}
          {teaching && <SignTeach capture={signs.capture} onCapture={signs.startCapture} disabled={!tracker.modelReady} />}
          {signs.mode === 'sign' && (
            <SignGuess live={signs.live} taught={words.length} onTeach={() => setMode('teach')} reducedMotion={reducedMotion} />
          )}
        </SignCamera>
      </div>
      {docked && (
        <div className="sg-dock">
          <div className="sg-dock-in">
            {teaching
              ? <SignWords words={words} capture={signs.capture} onForget={signs.forget} />
              : (
                <>
                  <SignCaption words={signs.caption} writeIn={writeIn} onClear={signs.clearCaption} reducedMotion={reducedMotion}
                    ghost={!islMode && signs.live?.status === 'holding' ? signs.live.word : null} />
                  {islMode && <IslSigns words={isl.words} />}
                </>
              )}
          </div>
        </div>
      )}
      {signs.saveFailed && <p className="tk-mono sg-save-failed" role="status">{SIGN.saveFailed}</p>}
      <p className="tk-mono tk-phone-only sg-honest">{honestNote}</p>
    </div>
  );
}
