/**
 * Deck -- the tape deck picture with its live parts: two turning reels, the
 * counter text, the VU needle and the REC lamp, placed at the % positions of
 * docs/design/lecture-intro.md (deck.css).
 *
 * One component, several motions. `state` only picks a class; deck.css says
 * what each class animates:
 *   idle     everything still
 *   rec      reels turn slowly, the needle swings, the lamp glows (recording)
 *   fast     reels turn fast, the needle swings (uploading)
 *   rew      reels turn backwards, fast (processing)
 *   failed   reels stopped, a snapped tape across the window
 *   intro    no motion of its own: lectureIntro.css animates the parts
 * With prefers-reduced-motion every state is still (deck.css).
 *
 * The picture is decoration: the screen says the same thing in words, so the
 * deck is one image to a screen reader, named by `label`.
 */

import deckUrl from '../assets/lecture/deck.webp';
import reelUrl from '../assets/lecture/reel.webp';
import './deck.css';

export default function Deck({ state = 'idle', counter = '', label, className = '' }) {
  return (
    <div className={`lc-deck lc-deck-${state} ${className}`} role={label ? 'img' : undefined}
      aria-label={label} aria-hidden={label ? undefined : 'true'}>
      <img className="lc-deck-body" src={deckUrl} alt="" />
      {/* Left reel, then right reel: the CSS tells them apart with ".reel + .reel". */}
      <img className="reel lc-reel-l" src={reelUrl} alt="" />
      <img className="reel lc-reel-r" src={reelUrl} alt="" />
      <span className="lc-deck-counter">{counter}</span>
      <span className="needle" />
      <span className="lamp" />
      {state === 'failed' && (
        <>
          <span className="lc-snap lc-snap-a" />
          <span className="lc-snap lc-snap-b" />
        </>
      )}
    </div>
  );
}
