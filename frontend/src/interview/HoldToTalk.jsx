/**
 * HoldToTalk -- the big push-to-talk button of a voice interview.
 *
 * Pointer events cover the mouse, a finger and a pen with one set of
 * handlers: down starts the press, up / cancel ends it.
 * setPointerCapture keeps the "up" coming to this button even if the
 * finger slides off it, so a press can never stay open by accident. The
 * space bar does the same from anywhere on the page (SessionScreen.jsx,
 * sessionState.spaceStartsTalk). `recording` changes its look and words.
 * touch-action: none (interview.css) stops a long touch from scrolling or
 * opening the phone's text-selection menu.
 */

import { TEXT } from './interviewContent.js';

const T = TEXT.session;

export default function HoldToTalk({ enabled, recording, onStart, onStop }) {
  function down(event) {
    if (!enabled || event.button > 0) return; // the main button or a touch only
    event.preventDefault();
    event.currentTarget.setPointerCapture?.(event.pointerId);
    onStart();
  }
  function up() {
    if (recording) onStop();
  }
  return (
    <div className="iv-hold-wrap">
      <button
        type="button"
        className={`tk-mono iv-hold${recording ? ' iv-hold-on' : ''}`}
        disabled={!enabled}
        aria-pressed={recording}
        onPointerDown={down}
        onPointerUp={up}
        onPointerCancel={up}
        onContextMenu={(e) => e.preventDefault()}
        // A keyboard user reaches the button with Tab; space on the focused
        // button is left to the page's space handler, which ignores buttons,
        // so Enter is the key here: press Enter to start, Enter again to stop.
        onKeyDown={(e) => {
          if (e.key !== 'Enter' || e.repeat) return;
          e.preventDefault();
          if (recording) onStop();
          else if (enabled) onStart();
        }}
      >
        <span className="iv-hold-dot" aria-hidden="true" />
        {recording ? T.release : T.hold}
      </button>
      <span className="tk-mono lc-meta">{T.holdKey}</span>
    </div>
  );
}
