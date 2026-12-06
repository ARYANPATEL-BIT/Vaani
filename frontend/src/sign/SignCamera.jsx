/**
 * SignCamera -- the big camera box: the mirrored video, the canvas with the
 * hand points on top (drawn by useHandTracker.js / drawHand.js), and the
 * overlays: lamp and "Cam 2 · 1 hand" top left, the ISL | My signs | Teach
 * switch top right, and the lower third (children) at the bottom.
 *
 * The video element exists from the moment the panel opens (hidden while
 * the camera is off), so the stream has somewhere to play before the zoom.
 * "Mirrored" is display only (CSS scaleX(-1) on video and canvas alike);
 * the landmarks stay in the camera's own direction.
 */

import { SIGN } from './signContent.js';

export default function SignCamera({
  camRef, videoRef, canvasRef, shown, zooming, hasHand, modelReady, capturing,
  mode, onMode, taught, reducedMotion, children,
}) {
  const label = capturing ? SIGN.capturing
    : !modelReady ? SIGN.loadingModel
      : mode === 'isl' ? SIGN.camIsl : SIGN.cam(hasHand);
  const lampOn = hasHand || capturing;
  const cls = ['sg-cam', shown ? '' : 'sg-cam-parked', zooming ? 'sg-cam-zoom' : '', capturing && !reducedMotion ? 'sg-cam-flash' : '']
    .filter(Boolean).join(' ');
  return (
    <div className={cls} ref={camRef} aria-hidden={!shown || undefined}>
      <video className="sg-video" ref={videoRef} muted playsInline aria-label={SIGN.camera} />
      <canvas className="sg-points" ref={canvasRef} aria-hidden="true" />
      <span className="sg-glare" aria-hidden="true" />
      <div className="sg-top">
        <span className="tk-mono sg-cam-label" role="status">
          <span className={`sg-lamp${lampOn ? ' sg-lamp-on' : ''}${lampOn && !reducedMotion ? ' sg-lamp-pulse' : ''}`} aria-hidden="true" />
          <span className={capturing ? 'sg-capturing' : undefined}>
            <span className="tk-wide-only">{label}</span>
            <span className="tk-phone-only">{capturing ? label : SIGN.camPhone}</span>
          </span>
        </span>
        <div className="tk-mono sg-switch" role="group" aria-label={SIGN.switchLabel}>
          <button type="button" aria-pressed={mode === 'isl'} onClick={() => onMode('isl')}>{SIGN.isl}</button>
          <button type="button" aria-pressed={mode === 'sign'} onClick={() => onMode('sign')}>{SIGN.sign}</button>
          <button type="button" aria-pressed={mode === 'teach'} onClick={() => onMode('teach')}>{SIGN.teach(taught)}</button>
        </div>
      </div>
      <div className="sg-lower">{children}</div>
    </div>
  );
}
