/**
 * talkControl.js -- click-to-talk in a voice interview, as plain JS (no React,
 * no browser APIs), so node tests every rule with fakes (talkControl.test.js).
 * useInterviewSession.js wires it to the real press (useAudioCapture) and a
 * timer.
 *
 * CLICK TO TALK. One click starts a recording (pttStart), the next sends it
 * (pttStop): the same ptt.start / ptt.end a hold-to-talk press sends, so the
 * server cannot tell the difference. The press's real state comes back in
 * onPress (idle / holding / stopping, ptt/pttPress.js).
 *
 * THE AUTO-SPLIT. The server ends a press by itself at [endpoint]
 * max_utterance_ms (30 s) and drops every frame after it. So a recording is
 * sent in PIECES under that cap: tick() runs every few hundred ms while
 * recording, reads the mic level, and splits the current piece
 *   - at the first quiet moment (level below quietLevel for quietMs) once
 *     the piece is quietFromMs long: a pause between words, a clean cut;
 *   - or, with no quiet moment, at splitAtMs.
 * A split is pttSplit (pttPress.split): ptt.end and ptt.start back to back,
 * no frame lost. The server joins the pieces' words into one answer (a
 * transcript that arrives after the next piece opened is carried into it,
 * turns.py). The student sees one recording: the timer counts from the
 * click, not from the piece.
 *
 * A BUTTON WHILE RECORDING (next, finish, end). The recording is sent first
 * (pttStop) and the button waits here until the press is fully over (ptt.end
 * sent, onPress idle). Then it goes out; the server holds it until the
 * piece's words are added (turns.py, the held button), so nothing is lost
 * and the answer is complete before the interview moves on.
 */

import { PRESS_STATES } from '../ptt/pttPress.js';

/**
 * @param {object} deps
 * @param {{start: function, stop: function, split: function}} deps.press - pttStart, pttStop, pttSplit
 * @param {function(string): boolean} deps.sendCommand - interview.command; false if not sent
 * @param {function(): number} deps.readLevel - mic level (RMS 0..1) since the last read
 * @param {function(): number} deps.now - milliseconds (performance.now, or a fake clock)
 * @param {{splitAtMs: number, quietFromMs: number, quietMs: number, quietLevel: number}} deps.limits
 */
export function createTalkControl({ press, sendCommand, readLevel, now, limits }) {
  let state = PRESS_STATES.IDLE; // the press's real state (onPress)
  let recording = false; // holding: the mic is being sent
  let startedAt = 0; // the click that started the recording
  let pieceAt = 0; // the start of the piece being recorded now
  let quietSince = null; // when the current quiet stretch began, or null
  let pending = null; // a button waiting for the recording to be sent

  function split() {
    press.split();
    pieceAt = now();
    quietSince = null;
  }

  return {
    get recording() {
      return recording;
    },

    /** The talk button or the space bar: start, or send what was said. */
    toggle() {
      if (recording) press.stop();
      else press.start();
    },

    /**
     * The press's real state changed. Returns the name of a waiting button
     * that has just been sent (the page then shows it as sent), or null.
     */
    onPress(next) {
      const was = recording;
      state = next;
      recording = state === PRESS_STATES.HOLDING;
      if (recording && !was) {
        startedAt = now();
        pieceAt = startedAt;
        quietSince = null;
      }
      if (state === PRESS_STATES.IDLE && pending !== null) {
        const name = pending;
        pending = null;
        return sendCommand(name) ? name : null;
      }
      return null;
    },

    /**
     * Every tick while recording: split the piece if it is time (module
     * doc). Returns the recording's length so far, for the timer.
     */
    tick() {
      if (!recording) return 0;
      const t = now();
      const piece = t - pieceAt;
      if (piece >= limits.splitAtMs) {
        split();
      } else if (piece >= limits.quietFromMs) {
        if (readLevel() < limits.quietLevel) {
          if (quietSince === null) quietSince = t;
          if (t - quietSince >= limits.quietMs) split();
        } else {
          quietSince = null;
        }
      } else {
        readLevel(); // keep the reading fresh: only the newest frame counts
      }
      return t - startedAt;
    },

    /**
     * A button. While a press is open (recording, or still stopping: its
     * ptt.end not sent yet), the recording is sent first and the button
     * waits (module doc): returns false (not sent yet). Otherwise it is sent
     * now: returns whether it went out. A second button while one waits
     * replaces it.
     */
    command(name) {
      if (state === PRESS_STATES.IDLE) return sendCommand(name);
      pending = name;
      press.stop(); // a no-op if it is already stopping
      return false;
    },

    /** The socket closed: a waiting button can no longer be sent. */
    dropped() {
      pending = null;
      state = PRESS_STATES.IDLE;
      recording = false;
    },
  };
}

/** "0:07", "1:23": a recording's length on the talk button. */
export function clock(ms) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}
