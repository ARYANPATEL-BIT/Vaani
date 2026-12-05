/**
 * LoginPanel -- the right side of /login ("Sign in v4", docs/design/login-v2/):
 * the step label, "Sign in / to take / the mic.", then what the current view
 * needs (intro text, the checking line, an alert, or the "Go to the studio"
 * button), and the studio pass: a card on a red lanyard holding only its
 * name, "Room 01" and Google's button.
 *
 * Google's button stays MOUNTED in every view but onair (hidden while
 * checking), so Google draws it once and the refused / error views reuse it
 * as "Use another account" / "Try again": clicking it opens Google's account
 * picker again.
 */

import { Link } from 'react-router-dom';
import GoogleButton from './GoogleButton.jsx';
import { ALERTS, TEXT, VIEWS } from './loginContent.js';

function Alert({ reason, refused }) {
  const a = ALERTS[reason];
  return (
    <div role="alert" className={`lg-alert${refused ? ' lg-alert-refused' : ''}`}>
      <span className="lg-mono lg-alert-tag">{a.tag}</span>
      <p className="lg-cd lg-alert-title">{a.title}</p>
      <p className="lg-alert-text">{a.text}</p>
    </div>
  );
}

// DEV preview only: a look-alike of Google's button, so the layout can be
// checked without a client ID. Not clickable.
function StandIn() {
  return <span className="lg-standin" aria-hidden="true"><span className="lg-standin-g">G</span>Sign in with Google</span>;
}

// The studio pass. The lanyard (two red straps and a clip) and the slot are
// drawn shapes, so they are hidden from screen readers; the card's words
// and Google's button are what is read.
function StudioPass({ view, onCredential, preview, ink }) {
  return (
    <div className="lg-pass-wrap">
      <svg className="lg-lanyard" aria-hidden="true" width="120" height="40" viewBox="0 0 120 40">
        <path d="M14 0 L52 34 M106 0 L68 34" stroke="var(--lg-red)" strokeWidth="8" />
        <rect x="46" y="24" width="28" height="16" rx="4" fill="var(--lg-text)" />
      </svg>
      <div className="lg-pass">
        <span className="lg-pass-slot" aria-hidden="true" />
        <div className="lg-pass-head">
          <span className="lg-cd lg-pass-name">{TEXT.pass}</span>
          <span className="lg-mono lg-pass-room">{TEXT.passRoom}</span>
        </div>
        {view === 'checking' && (
          <button type="button" className="lg-locked" disabled aria-busy="true">{TEXT.checkingButton}</button>
        )}
        {/* hidden, not unmounted, while checking: Google's frame survives. */}
        <div hidden={view === 'checking'}>
          {preview ? <StandIn /> : <GoogleButton onCredential={onCredential} ink={ink} />}
        </div>
      </div>
    </div>
  );
}

export default function LoginPanel({ view, reason, name, onCredential, preview, ink }) {
  const v = VIEWS[view];
  const [line1, line2, line3, stop] = TEXT.title;
  return (
    <div className="lg-panel">
      <span className="lg-mono lg-step">{v.step}</span>
      <h1 className="lg-cd lg-title">
        {line1}<br />{line2}<br />
        <span className={view === 'onair' ? 'lg-title-lit' : 'lg-outline'}>{line3}</span>
        <span className="lg-red">{stop}</span>
      </h1>

      <div className="lg-action" aria-live="polite">
        {view === 'off' && (
          <p className="lg-intro">
            <span className="lg-wide-only">{TEXT.intro}</span>
            <span className="lg-phone-only">{TEXT.introShort}</span>
          </p>
        )}
        {view === 'checking' && <p className="lg-intro">{TEXT.checking}<span className="lg-blink">…</span></p>}
        {(view === 'refused' || view === 'error') && <Alert reason={reason} refused={view === 'refused'} />}
        {view === 'onair' && (
          <>
            <p className="lg-intro" role="status">
              {TEXT.onAir[0]}<b>{name}</b>{TEXT.onAir[1]}<span className="lg-blink">…</span>
            </p>
            <Link to="/talk" replace className="lg-mono lg-go">
              <span className="lg-go-dot" aria-hidden="true" />{TEXT.goToStudio}
            </Link>
          </>
        )}
        {view !== 'onair' && <StudioPass view={view} onCredential={onCredential} preview={preview} ink={ink} />}
      </div>
    </div>
  );
}
