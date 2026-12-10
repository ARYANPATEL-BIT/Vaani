/**
 * TalkToggle -- the big click-to-talk button of a voice interview.
 *
 * Click once: recording starts (red, pulsing, a running timer such as 0:07).
 * Click again: the recording is sent, as releasing a push-to-talk button
 * would (talkControl.js does both). A plain onClick, so the mouse, a finger,
 * a pen and the keyboard (Enter or Space on the focused button) all work the
 * same way. The space bar also toggles it from anywhere on the page
 * (SessionScreen.jsx, sessionState.spaceToggles).
 *
 * Accessibility: aria-pressed says whether it is recording, and the state is
 * also in the button's visible words ("Click to talk", "Recording 0:07",
 * "Sending...") and in the line under it.
 */

import { TEXT } from './interviewContent.js';
import { clock } from './talkControl.js';

const T = TEXT.session;

export default function TalkToggle({ enabled, recording, sending, elapsedMs, onToggle }) {
  let words = T.clickToTalk;
  if (recording) words = T.recordingNow;
  else if (sending) words = T.sending;
  return (
    <div className="iv-talk-wrap">
      <button
        type="button"
        className={`tk-mono iv-talk${recording ? ' iv-talk-on' : ''}`}
        disabled={!enabled}
        aria-pressed={recording}
        onClick={onToggle}
      >
        <span className="iv-talk-dot" aria-hidden="true" />
        <span>{words}</span>
        {recording && <span className="iv-talk-time">{clock(elapsedMs)}</span>}
      </button>
      <span className="tk-mono lc-meta">{recording ? T.clickToSend : T.talkKey}</span>
    </div>
  );
}
