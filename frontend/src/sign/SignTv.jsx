/**
 * SignTv -- the red TV (assets/sign/monitor.webp) shown while the camera is
 * off. Its screen shows a test card drawn in code (SVG), placed at the
 * README's % position of the screen inside the picture. screenRef is that
 * screen: the zoom (zoom.js) starts from its rectangle.
 *
 * The tally lamp lights only while the camera is starting. Nothing here
 * moves on its own while the camera is off.
 */

import monitorUrl from '../assets/sign/monitor.webp';
import { SIGN, TEST_CARD_BARS, TV } from './signContent.js';

const pct = (n) => `${n}%`;

export default function SignTv({ tvRef, screenRef, lit }) {
  const s = TV.screen;
  const bar = 328 / TEST_CARD_BARS.length;
  return (
    <div className="sg-tv" ref={tvRef} role="img" aria-label={SIGN.tvAlt}>
      <img className="sg-tv-img" src={monitorUrl} alt="" draggable="false" />
      <div className="sg-tv-screen" ref={screenRef}
        style={{ left: pct(s.left), top: pct(s.top), width: pct(s.width), height: pct(s.height) }}>
        <svg viewBox="0 0 328 246" width="100%" height="100%" preserveAspectRatio="none" aria-hidden="true">
          {TEST_CARD_BARS.map((c, i) => <rect key={c} x={i * bar} y="0" width={bar + 0.5} height="160" fill={c} />)}
          <rect x="0" y="160" width="328" height="86" fill="#0B0A09" />
          <circle cx="164" cy="120" r="56" fill="none" stroke="#141312" strokeWidth="3" opacity=".55" />
          <rect x="96" y="104" width="136" height="32" fill="#0B0A09" />
          <text x="164" y="125" textAnchor="middle" className="sg-card-text" fontSize="12" letterSpacing="2" fill="#EEE9DF">{SIGN.noSignal}</text>
          <text x="164" y="200" textAnchor="middle" className="sg-card-text" fontSize="8" letterSpacing="1.2" fill="#A39D92">{SIGN.cameraOffCard}</text>
        </svg>
        <span className="sg-glare" aria-hidden="true" />
      </div>
      <span className={lit ? 'sg-tally sg-tally-on' : 'sg-tally'} aria-hidden="true"
        style={{ left: pct(TV.lamp.left), top: pct(TV.lamp.top), width: pct(TV.lamp.size) }} />
    </div>
  );
}
