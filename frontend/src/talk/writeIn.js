/**
 * writeIn.js -- may this typed message be sent now? Pure: Node
 * tests it (writeIn.test.js).
 *
 * The server refuses a user.text in three cases (docs/contracts.md 2.10):
 * over the length limit, within the minimum interval of the last accepted
 * one, and while the user is speaking (turn.state listening). The page
 * knows all three facts already, so it checks first and shows a quiet note
 * instead of sending a message it knows will bounce. The server still
 * checks; its BAD_MESSAGE is the fallback.
 *
 * Sending while Vaani is thinking or speaking is NOT refused: the server
 * treats it as a barge-in (contracts.md 2.7), like speech.
 *
 * Sending with no session open is not refused either: useWriteIn.js opens
 * one and sends when session.started arrives. The only "off air" note is
 * for when that session could not be opened (sessionFailed).
 */

import { TURN_STATES, USER_TEXT_MAX_CHARS, USER_TEXT_MIN_INTERVAL_MS } from '../turnState/turnContracts.js';

export const WRITE_IN_NOTES = {
  // Shown only when Send had to open a session and it failed to open
  // (useWriteIn.js). The error banner says why; the text is still in the box.
  sessionFailed: 'Not sent: the session did not open. Send again to retry.',
  tooLong: `Over ${USER_TEXT_MAX_CHARS} characters. Make it shorter to send.`,
  speaking: 'You are speaking. Send it after your turn.',
  tooSoon: 'One message a second. Try again in a moment.',
  // The server refused it (BAD_MESSAGE) with text that is not a plain
  // sentence: this instead (useWriteIn.js logs the server's text).
  refused: "That message wasn't sent. Change it, then send it again.",
};

/**
 * @param {object} s
 * @param {string} s.text - what is in the box
 * @param {string} s.turnState - useTurnState's state
 * @param {number|null} s.lastAcceptedAt - when the last accepted message was sent (ms)
 * @param {number} s.now - the same clock as lastAcceptedAt
 * @returns {{ reason: 'empty'|'tooLong'|'speaking'|'tooSoon', note: string|null } | null}
 *   null: send it. 'empty' has no note: Send is simply off.
 */
export function checkWriteIn({ text, turnState, lastAcceptedAt, now }) {
  const trimmed = (text || '').trim();
  if (!trimmed) return { reason: 'empty', note: null };
  if (trimmed.length > USER_TEXT_MAX_CHARS) return { reason: 'tooLong', note: WRITE_IN_NOTES.tooLong };
  if (turnState === TURN_STATES.LISTENING) return { reason: 'speaking', note: WRITE_IN_NOTES.speaking };
  if (lastAcceptedAt !== null && now - lastAcceptedAt < USER_TEXT_MIN_INTERVAL_MS) {
    return { reason: 'tooSoon', note: WRITE_IN_NOTES.tooSoon };
  }
  return null;
}

/** True when the box holds more than the limit (the counter turns red). */
export function isOverLimit(text) {
  return (text || '').trim().length > USER_TEXT_MAX_CHARS;
}
