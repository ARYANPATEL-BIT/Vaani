/**
 * signSession.js -- the three decisions that tie the Sign panel to the
 * conversation session. Pure: no React, no browser; Node tests it
 * (signSession.test.js). StudioPage.jsx asks these and does what they say.
 *
 * The rule they implement: in Sign mode nothing is started or ended by
 * hand (there is no Talk and no End button), and the microphone is never
 * used.
 *   1. The camera goes live, or Write in's Send is pressed, and no session
 *      is open -> open one, without the mic (sessionOnSignStart).
 *   2. Sign is on and the mic is still running (a spoken session was open
 *      when Sign was turned on) -> stop the mic but keep the session
 *      (micStep). Not always at once: see micStep.
 *   3. The Sign panel closes (Sign · on pressed again, Esc, or the page
 *      is left) -> end the session (sessionOnSignClose).
 */

// wsStatus values (useAudioCapture) that mean a session is open or opening.
const OPEN_OR_OPENING = ['connecting', 'connected', 'ready'];

/**
 * Something in the Sign panel needs a session: the camera has just gone
 * live, or a typed message was sent with no session open (camera off).
 * @param {{ wsStatus: string }} s - useAudioCapture's wsStatus
 * @returns {'open'|'keep'} open: start a session without the mic.
 *   keep: one is already open (or opening); use that one.
 */
export function sessionOnSignStart({ wsStatus }) {
  return OPEN_OR_OPENING.includes(wsStatus) ? 'keep' : 'open';
}

/**
 * What to do with the microphone right now.
 *
 * Why not always "stop" at once: the server ends a spoken turn by counting
 * silent FRAMES (backend/vaani/endpoint.py). Cut the frames while the user is
 * mid-sentence (turn.state listening) and that turn never ends, and the
 * server refuses every user.text with "you are speaking" (contracts.md
 * 2.10). So we let the open turn finish first; a push-to-talk press is
 * closed properly with ptt.end.
 *
 * @param {object} s
 * @param {boolean} s.signOn - the Sign panel is open (not closing)
 * @param {boolean} s.micOn - useAudioCapture's micStatus is 'active'
 * @param {string} s.turnState - useTurnState's state
 * @param {string} s.pressState - useAudioCapture's pressState: idle|holding|stopping
 * @returns {'none'|'endPress'|'wait'|'stop'}
 *   none: nothing to do. endPress: call pttStop (sends ptt.end).
 *   wait: a turn or press is still closing; ask again on the next change.
 *   stop: stop the mic now; the session stays.
 */
export function micStep({ signOn, micOn, turnState, pressState }) {
  if (!signOn || !micOn) return 'none';
  if (pressState === 'holding') return 'endPress';
  if (pressState === 'stopping' || turnState === 'listening') return 'wait';
  return 'stop';
}

/**
 * The Sign panel is closing (Sign · on pressed again, or Esc).
 * @param {{ wsStatus: string }} s
 * @returns {'end'|'none'} end: close the session (it was the signing one).
 */
export function sessionOnSignClose({ wsStatus }) {
  return OPEN_OR_OPENING.includes(wsStatus) ? 'end' : 'none';
}
