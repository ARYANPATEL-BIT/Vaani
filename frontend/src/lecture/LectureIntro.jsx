/**
 * LectureIntro -- the 4.5 s first-visit intro on /observe: a tape deck flies
 * out of the visible Lecture icon (the rail's, or the phone bar's), records while PLAN -> TAPE
 * -> REPORT appears, and flies back in. Spec: docs/design/lecture-intro.md.
 * The deck is the same Deck.jsx the lecture screens use, in its "intro"
 * state (no motion of its own). All the motion is CSS keyframes in
 * lectureIntro.css; this file only puts the pieces on screen, measures
 * where the icon is, and keeps time.
 *
 * It reports to LecturePage through onPhase:
 *   "running"  both pictures loaded, the animation has started
 *   "done"     it ran to the end (LecturePage then marks it seen)
 *   "none"     a picture failed to load: no intro, nothing marked
 * If the page is left first, the cleanup stops everything and nothing is
 * reported, so the intro plays again next time (spec rule 2).
 */

import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { CassetteTape } from 'lucide-react';
import { LECTURE_INTRO_MS, OBSERVE_PATH } from '../config.js';
import deckUrl from '../assets/lecture/deck.webp';
import reelUrl from '../assets/lecture/reel.webp';
import Deck from './Deck.jsx';
import './lectureIntro.css';

/**
 * Where the deck starts and ends: the centre of the Lecture icon you can
 * see, read with getBoundingClientRect (the element's box on screen, in
 * px). There are two: the rail's (RailNav.jsx) and, on a phone, the bottom
 * bar's (PhoneNav.jsx). CSS hides one of them, and a hidden element has a
 * zero-size box, so the first one with a size is the visible one.
 * No icon on screen (hidden, zero size, off screen): the screen centre.
 * The deck's own centre is the stage's: half the width, 41 % of the height
 * (--cy in lectureIntro.css).
 */
function measure() {
  const w = document.documentElement.clientWidth; // the stage's width (no scrollbar)
  const h = window.innerHeight;
  const icons = document.querySelectorAll(`.tk-rail a[href="${OBSERVE_PATH}"] svg, .tk-phonenav a[href="${OBSERVE_PATH}"] svg`);
  const r = [...icons].map((el) => el.getBoundingClientRect()).find((b) => b.width > 0 && b.height > 0) ?? null;
  const onScreen = r && r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 && r.left < w && r.top < h;
  const ix = onScreen ? r.left + r.width / 2 : w / 2;
  const iy = onScreen ? r.top + r.height / 2 : h / 2;
  return {
    '--ix': `${ix}px`, '--iy': `${iy}px`,
    '--dx': `${ix - w / 2}px`, '--dy': `${iy - h * 0.41}px`,
  };
}

export default function LectureIntro({ onPhase }) {
  const [vars, setVars] = useState(null); // null until both pictures are ready

  useEffect(() => {
    // `alive` turns false when the component goes away (the page is left, or
    // React's development double-run). A late promise then does nothing.
    let alive = true;
    let timer;
    // decode() resolves once the picture is loaded and ready to draw, and
    // rejects if it fails to load (spec rule 4). Waiting for both means the
    // deck never flies in half drawn.
    const ready = [deckUrl, reelUrl].map((src) => {
      const img = new Image();
      img.src = src;
      return img.decode();
    });
    Promise.all(ready).then(
      () => {
        if (!alive) return;
        setVars(measure()); // measured now, when it starts, not at page load
        onPhase('running');
        timer = setTimeout(() => onPhase('done'), LECTURE_INTRO_MS);
      },
      () => { if (alive) onPhase('none'); },
    );
    return () => { alive = false; clearTimeout(timer); };
  }, [onPhase]);

  if (!vars) return null;

  // A portal draws the overlay as a child of <body>, outside the page. The
  // page is scaled during the intro (.ix-arrive), and a position: fixed box
  // inside a transformed parent is pinned to that parent, not the screen.
  return createPortal(
    <div
      className="ix-stage"
      style={{ ...vars, '--intro-ms': `${LECTURE_INTRO_MS}ms` }}
      aria-hidden="true" /* decoration: screen readers skip it (rule 5) */
    >
      <div className="ix-ink" />
      <div className="ix-ring ix-r1" />
      <div className="ix-icon"><CassetteTape size={20} strokeWidth={1.8} /></div>
      <div className="ix-ring ix-r2" />
      <div className="ix-fx">
        <div className="ix-fy">
          <div className="ix-fs">
            <Deck state="intro" counter={'\u25CF REC'} />
          </div>
        </div>
      </div>
      <div className="ix-words">
        <span className="ix-w ix-w1">Plan</span>
        <span className="ix-a ix-a1">{'\u2192'}</span>
        <span className="ix-w ix-w2">Tape</span>
        <span className="ix-a ix-a2">{'\u2192'}</span>
        <span className="ix-w ix-w3">Report</span>
      </div>
    </div>,
    document.body,
  );
}
