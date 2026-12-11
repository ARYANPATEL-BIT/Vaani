/**
 * turnContracts.js — Shared contract definitions, validators, and error formatters
 * for conversational turn states and error conditions.
 *
 * Wire protocol source:
 * - backend/vaani/protocol.py (ErrorCode, TurnState, AgentText, AgentDone, TurnStateMessage)
 * - backend/vaani/turn_state.py (turn state transitions)
 * - docs/contracts.md §2.3 (Error codes), §2.4 (Transcripts), §2.5 (Agent turn)
 */

import { looksTechnical } from '../api/plainError.js';

export const TURN_STATES = {
  IDLE: 'idle',
  LISTENING: 'listening',
  THINKING: 'thinking',
  SPEAKING: 'speaking',
  CANCELLING: 'cancelling',
};

export const VALID_TURN_STATES = new Set(Object.values(TURN_STATES));

/**
 * Stable wire error codes from backend/vaani/protocol.py ErrorCode.
 */
export const ERROR_CODES = {
  SESSION_NOT_STARTED: 'SESSION_NOT_STARTED',
  UNSUPPORTED_FORMAT: 'UNSUPPORTED_FORMAT',
  BAD_FRAME_SIZE: 'BAD_FRAME_SIZE',
  BAD_MESSAGE: 'BAD_MESSAGE',
  UNKNOWN_MESSAGE_TYPE: 'UNKNOWN_MESSAGE_TYPE',
  ASR_FAILED: 'ASR_FAILED',
  LLM_FAILED: 'LLM_FAILED',
  INPUT_REJECTED: 'INPUT_REJECTED',
  TTS_FAILED: 'TTS_FAILED',
};

/**
 * What the user reads for each server error code (docs/contracts.md §2.3):
 * what did not work and what to do, in plain words. The codes and the
 * server's own text never reach the screen; useAudioCapture.js logs them to
 * console.debug. The last five are faults in the page's own messages, not
 * in anything the user did, so they all say the same thing.
 */
const SESSION_PROBLEM = 'Something went wrong with this conversation. Reconnect, then try again.';
export const ERROR_DETAILS = {
  [ERROR_CODES.ASR_FAILED]: "Vaani didn't catch that. Say it again.",
  [ERROR_CODES.LLM_FAILED]: "Vaani couldn't answer just now. This is usually temporary: ask again in a moment.",
  [ERROR_CODES.INPUT_REJECTED]: "Vaani can't answer that one. Try asking another way.",
  [ERROR_CODES.TTS_FAILED]: "Vaani's reply couldn't be spoken just now. Ask again in a moment.",
  [ERROR_CODES.SESSION_NOT_STARTED]: SESSION_PROBLEM,
  [ERROR_CODES.UNSUPPORTED_FORMAT]: SESSION_PROBLEM,
  [ERROR_CODES.BAD_FRAME_SIZE]: SESSION_PROBLEM,
  [ERROR_CODES.BAD_MESSAGE]: SESSION_PROBLEM,
  [ERROR_CODES.UNKNOWN_MESSAGE_TYPE]: SESSION_PROBLEM,
};
export const UNKNOWN_FAILURE = "Vaani couldn't do that just now. Try again in a moment.";

/**
 * The plain sentence for a server error. A code we do not know yet falls
 * back to the server's message only if it reads as a plain sentence
 * (plainError.js), else to UNKNOWN_FAILURE.
 *
 * @param {string} code - Stable error code from protocol.
 * @param {string} [serverMessage] - Optional message sent by backend.
 * @returns {string} User-facing explanation string.
 */
export function formatServerError(code, serverMessage) {
  if (code && ERROR_DETAILS[code]) return ERROR_DETAILS[code];
  if (typeof serverMessage === 'string' && serverMessage.trim() && !looksTechnical(serverMessage)) {
    return serverMessage.trim();
  }
  return UNKNOWN_FAILURE;
}

/**
 * Validate incoming turn.state control message.
 *
 * @param {object} msg - Parsed JSON message from server.
 * @returns {{ valid: boolean, state?: string, turnId?: string|null, error?: string }}
 */
export function validateTurnState(msg) {
  if (!msg || typeof msg !== 'object') {
    return { valid: false, error: 'Message must be an object' };
  }
  if (msg.type !== 'turn.state') {
    return { valid: false, error: `Invalid message type '${msg.type}', expected 'turn.state'` };
  }
  if (!VALID_TURN_STATES.has(msg.state)) {
    return { valid: false, error: `Invalid turn state '${msg.state}'` };
  }
  return {
    valid: true,
    state: msg.state,
    turnId: msg.turn_id ?? null,
  };
}

/**
 * Validate incoming agent.text streamed delta message.
 *
 * @param {object} msg - Parsed JSON message.
 * @returns {{ valid: boolean, delta?: string, turnId?: string, error?: string }}
 */
export function validateAgentText(msg) {
  if (!msg || typeof msg !== 'object') {
    return { valid: false, error: 'Message must be an object' };
  }
  if (msg.type !== 'agent.text') {
    return { valid: false, error: `Invalid message type '${msg.type}', expected 'agent.text'` };
  }
  if (typeof msg.turn_id !== 'string' || !msg.turn_id) {
    return { valid: false, error: 'Missing or non-string turn_id' };
  }
  if (typeof msg.delta !== 'string') {
    return { valid: false, error: 'Missing or non-string delta' };
  }
  return {
    valid: true,
    delta: msg.delta,
    turnId: msg.turn_id,
  };
}

/**
 * Validate incoming agent.done completion message.
 *
 * @param {object} msg - Parsed JSON message.
 * @returns {{ valid: boolean, text?: string, turnId?: string, error?: string }}
 */
export function validateAgentDone(msg) {
  if (!msg || typeof msg !== 'object') {
    return { valid: false, error: 'Message must be an object' };
  }
  if (msg.type !== 'agent.done') {
    return { valid: false, error: `Invalid message type '${msg.type}', expected 'agent.done'` };
  }
  if (typeof msg.turn_id !== 'string' || !msg.turn_id) {
    return { valid: false, error: 'Missing or non-string turn_id' };
  }
  if (typeof msg.text !== 'string') {
    return { valid: false, error: 'Missing or non-string text' };
  }
  return {
    valid: true,
    text: msg.text,
    turnId: msg.turn_id,
  };
}

/**
 * Validate incoming error message.
 *
 * @param {object} msg - Parsed JSON message.
 * @returns {{ valid: boolean, code?: string, message?: string, error?: string }}
 */
export function validateErrorMessage(msg) {
  if (!msg || typeof msg !== 'object') {
    return { valid: false, error: 'Message must be an object' };
  }
  if (msg.type !== 'error') {
    return { valid: false, error: `Invalid message type '${msg.type}', expected 'error'` };
  }
  if (typeof msg.code !== 'string') {
    return { valid: false, error: 'Missing or non-string code' };
  }
  return {
    valid: true,
    code: msg.code,
    message: typeof msg.message === 'string' ? msg.message : '',
  };
}

/**
 * Reply languages of session.start (protocol v0.10, docs/contracts.md §2.3):
 * 'any' lets the reply follow the user's language; 'en' / 'hi' force one.
 */
export const REPLY_LANGUAGES = ['any', 'en', 'hi'];

/**
 * The session.start message. A plain function, outside the hook, so a plain
 * Node test can check exactly what the browser sends.
 *
 * `interviewId` (protocol v0.14, the mock interview): sent as interview_id
 * only when given, so a talk session's message is exactly what it was.
 *
 * @param {{ persona: string, mode: 'vad'|'ptt', replyLanguage: string,
 *           audio: { sample_rate: number, channels: number, frame_ms: number },
 *           interviewId?: string|null }} fields
 * @returns {object} the JSON payload, not yet stringified.
 */
export function buildSessionStart({ persona, mode, replyLanguage, audio, interviewId = null }) {
  const start = { type: 'session.start', persona, mode, reply_language: replyLanguage, audio };
  return interviewId ? { ...start, interview_id: interviewId } : start;
}

/** One of the interview's buttons (protocol v0.14, section 2.11). */
export const INTERVIEW_COMMAND_TYPE = 'interview.command';

/**
 * The reply language the SERVER confirmed in session.started. The server's
 * value wins, as for mode: an older server sends none, and then replies
 * follow the user's language ('any') whatever we asked for.
 *
 * @param {object} msg - a session.started message.
 * @returns {'any'|'en'|'hi'}
 */
export function confirmedReplyLanguage(msg) {
  return REPLY_LANGUAGES.includes(msg?.reply_language) ? msg.reply_language : 'any';
}

/**
 * Text input (protocol v0.13, docs/contracts.md §2.10): user.text carries a
 * finished typed or signed message, answered like a spoken turn. The two
 * limits mirror [gateway] max_user_text_chars and min_text_interval_ms in
 * backend/config.toml. The server enforces them (BAD_MESSAGE) whatever the
 * page does; these let the page warn before sending.
 */
export const USER_TEXT_TYPE = 'user.text';
export const USER_TEXT_MAX_CHARS = 500;
export const USER_TEXT_MIN_INTERVAL_MS = 1000;
