/**
 * FeatureSection -- "04 Observe" and "05 Interview": the same layout twice.
 * An eyebrow and a big heading, then a column of text (paragraph, chips,
 * a button into the app) beside an animated dark card. `flip` puts the
 * card on the left, so the two sections do not look like copies.
 *
 * The card plays once, when it first scrolls into view. An
 * IntersectionObserver (the browser telling us "this element is now on
 * screen", without us measuring on every scroll) adds the class
 * lp-fcard-play. Every moving piece in the card is a CSS animation that
 * waits, paused, until that class arrives (sections.css). Under reduced
 * motion those animations do not exist at all, so the card simply shows
 * its finished state.
 */

import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import Arrow from './Arrow.jsx';

// Play once a third of the card is visible: enough that the start is seen.
const PLAY_AT = 0.35;

export default function FeatureSection({ content, to, Card, flip = false }) {
  const cardRef = useRef(null);
  const [play, setPlay] = useState(false);

  useEffect(() => {
    const io = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setPlay(true);
        io.disconnect(); // once is enough: the card never replays
      }
    }, { threshold: PLAY_AT });
    io.observe(cardRef.current);
    return () => io.disconnect(); // cleanup: the page was left first
  }, []);

  const titleId = `lp-${content.id}-title`;
  return (
    <section id={content.id} className={flip ? 'lp-feature-sec lp-feature-flip' : 'lp-feature-sec'}
      aria-labelledby={titleId}>
      <div className="lp-wrap lp-feature">
        <div className="lp-feature-head">
          <h2 id={titleId} className="lp-cd lp-h2 lp-feature-title">{content.title}</h2>
          <p className="lp-mono lp-eyebrow">{content.eyebrow}</p>
        </div>
        <div className="lp-feature-grid">
          <div className="lp-feature-text">
            <p className="lp-feature-p">{content.text}</p>
            <ul className="lp-chips">
              {content.chips.map((c) => <li key={c} className="lp-mono lp-chip">{c}</li>)}
            </ul>
            <Link to={to} className="lp-mono lp-pill lp-pill-lg lp-feature-cta">{content.button}<Arrow /></Link>
          </div>
          {/* The card is a picture of the feature with made-up text; the
              paragraph beside it says the same in words, so screen readers
              skip it. */}
          <div ref={cardRef} className={play ? 'lp-fcard lp-on-ink lp-fcard-play' : 'lp-fcard lp-on-ink'}
            aria-hidden="true">
            <Card card={content.card} />
          </div>
        </div>
      </div>
    </section>
  );
}
