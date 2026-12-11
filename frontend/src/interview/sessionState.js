/**
 * sessionState.js -- the live mock interview (SHARED PROTOCOL v0.14,
 * docs/contracts.md section 2.11) as pure functions: no React, no socket,
 * no config.js, so node tests every rule (sessionState.test.js).
 * useInterviewSession.js feeds `reduce` every event; SessionScreen.jsx only
 * draws what it returns and asks `buttonsFor` what may be pressed.
 *
 * A REDUCER is one function (state, event) -> new state. Every server message
 * and every local action (a press, a typed piece, a button) is an event, so
 * the whole session's logic is in one place and can be replayed in a test.
 *
 * PHASES (state.phase):
 *   connecting    the socket is opening; nothing can be pressed
 *   speaking      the interviewer is talking (turn.state thinking/speaking
 *                 of an agent turn); a press or typed piece cuts it
 *   ready         idle: the student may answer or press a button
 *   recording     click-to-talk is on (local: the press is open). It ignores
 *                 the server's turn states: an auto-split (talkControl.js)
 *                 makes the server end one piece and open the next
 *                 (thinking, cancelling, listening) while the student is
 *                 still talking, and the page must stay "recording"
 *   transcribing  a piece was sent ("Sending..."); waiting for
 *                 interview.answer and idle
 *   waiting       a button was sent; waiting for its turn to finish
 *   judging       interview.judging: "next" is being judged (follow-up
 *                 questions on). Only End may be pressed: anything else
 *                 would cut the judge and cost a second request. It ends
 *                 with interview.follow_up or interview.question (the
 *                 interviewer then speaks), interview.ended, or the turn
 *                 being cut (cancelling) or going idle
 *   ended         interview.ended: scoring has started on the server
 *   dropped       the socket closed before the end
 * A piece's turn also goes thinking on the server: while the phase is
 * transcribing that thinking is the transcription, not the interviewer, so
 * it stays transcribing.
 *
 * FOLLOW-UPS. interview.follow_up keeps the question open with one more
 * question under it: the answer so far moves to `firstAnswer` (shown
 * dimmed) and `answer` starts again, because from now on interview.answer
 * carries the answer to the follow-up.
 */

import { SESSION_NOTES } from './interviewContent.js';

export const PHASES = ['connecting', 'speaking', 'ready', 'recording', 'transcribing', 'waiting', 'judging', 'ended', 'dropped'];

/** A new session. `input`: 'voice' (click to talk) or 'text' (typed). */
export function initialSession(input) {
  return {
    input,
    phase: 'connecting',
    index: null, // the open question, 0-based
    total: null,
    question: '',
    answer: '', // the WHOLE answer so far (interview.answer replaces it)
    followUp: null, // the follow-up question's text, once asked
    firstAnswer: '', // the answer given before the follow-up (shown dimmed)
    hint: null, // the hint's text once given
    said: '', // the interviewer's words of the current turn
    note: null, // the last server error, in words
    endReason: null,
  };
}

const OVER = new Set(['ended', 'dropped']);

// The judge has answered: the interviewer now speaks the follow-up or the
// next question (its turn is already speaking, so no turn.state follows).
const afterJudging = (phase) => (phase === 'judging' ? 'speaking' : phase);

function onServer(state, msg) {
  switch (msg.type) {
    case 'interview.question':
      return {
        ...state, index: msg.index, total: msg.total, question: msg.text, answer: '', hint: null, said: '',
        followUp: null, firstAnswer: '', phase: afterJudging(state.phase),
      };
    case 'interview.judging':
      return msg.index === state.index ? { ...state, phase: 'judging' } : state;
    case 'interview.follow_up':
      if (msg.index !== state.index) return state;
      return { ...state, followUp: msg.text, firstAnswer: state.answer, answer: '', phase: afterJudging(state.phase) };
    case 'interview.answer':
      return msg.index === state.index ? { ...state, answer: msg.text } : state;
    case 'interview.hint':
      return msg.index === state.index ? { ...state, hint: msg.text } : state;
    case 'interview.ended':
      return { ...state, phase: 'ended', endReason: msg.reason };
    case 'agent.text':
      return { ...state, said: state.said + (msg.delta ?? '') };
    case 'error': {
      // ASR_FAILED, INPUT_REJECTED, BAD_MESSAGE...: a plain note, never
      // fatal. The server's text is not shown (useInterviewSession logs it).
      const note = SESSION_NOTES[msg.code] ?? SESSION_NOTES.other;
      // BAD_MESSAGE is a REFUSAL of what was just sent (a typed piece sent
      // too soon after the last, a second button while one waits): no turn
      // follows it, so the page would wait for ever. Nothing happened;
      // the student may send it again.
      const refused = msg.code === 'BAD_MESSAGE' && (state.phase === 'transcribing' || state.phase === 'waiting');
      return { ...state, note, phase: refused ? 'ready' : state.phase };
    }
    case 'turn.state': {
      if (OVER.has(state.phase) || state.phase === 'recording') return state;
      if (msg.state === 'idle') return { ...state, phase: 'ready' };
      // "Okay." is spoken while judging: still judging. A cut (cancelling)
      // falls through to the interviewer's own turn below.
      if (state.phase === 'judging' && msg.state !== 'cancelling') return state;
      if (state.phase === 'transcribing') {
        // The student's own piece: listening (the press or text arrived),
        // cancelling (it cut the interviewer), then thinking (transcribing).
        return state;
      }
      if (msg.state === 'listening') return { ...state, phase: 'transcribing', note: null };
      // A button's turn starting: stay "waiting" until it speaks or ends.
      if (state.phase === 'waiting' && msg.state !== 'speaking') return state;
      // The interviewer's own turn (thinking, speaking, cancelling). A new
      // turn from ready starts a new caption; command.sent already cleared it.
      const said = state.phase === 'ready' ? '' : state.said;
      return { ...state, phase: 'speaking', said };
    }
    default:
      return state;
  }
}

/**
 * The next state. `event`: { type: 'server', msg } for a socket message,
 * or a local one: 'press.start', 'press.end', 'text.sent', 'command.sent',
 * 'closed' (the socket closed).
 */
export function reduce(state, event) {
  if (event.type === 'server') return onServer(state, event.msg);
  if (OVER.has(state.phase)) return state;
  switch (event.type) {
    case 'press.start':
      return { ...state, phase: 'recording', note: null };
    case 'press.end':
      return state.phase === 'recording' ? { ...state, phase: 'transcribing' } : state;
    case 'text.sent':
      return { ...state, phase: 'transcribing', note: null };
    case 'command.sent':
      return { ...state, phase: 'waiting', note: null, said: '' };
    case 'closed':
      return { ...state, phase: 'dropped' };
    default:
      return state;
  }
}

/** "Question 3 of 9", or null before the first question. */
export function questionLabel(state) {
  if (state.index === null || state.total === null) return null;
  return `Question ${state.index + 1} of ${state.total}`;
}

/** The last question: "next" ends the interview, so it reads "Finish". */
export const isLast = (state) => state.total !== null && state.index === state.total - 1;

/**
 * What may be pressed now. The rules (contracts.md 2.11): nothing while
 * connecting, waiting for a button, or after the end; only end while
 * judging (open is false then); skip, hint, redo and replay never while a
 * piece is recorded or transcribed (its words would be lost or land on the
 * next question); next (finish) and end DO work while recording: the
 * recording is sent first and the button waits until its words are added
 * (talkControl.js); talking or typing also cuts the interviewer's speech, so
 * both work while it speaks; redo needs an answer to clear; a second hint
 * is pointless.
 */
export function buttonsFor(state) {
  const open = state.phase === 'ready' || state.phase === 'speaking';
  const live = !OVER.has(state.phase) && state.phase !== 'connecting' && state.index !== null;
  return {
    talk: state.input === 'voice' && (open || state.phase === 'recording'),
    type: state.input === 'text' && open,
    next: (open || state.phase === 'recording') && state.index !== null,
    nextLabel: isLast(state) ? 'Finish' : 'Next',
    skip: open && state.index !== null,
    hint: open && state.index !== null && state.hint === null,
    replay: open && state.index !== null,
    redo: open && state.answer.trim() !== '',
    end: live && state.phase !== 'waiting',
  };
}

// Where a typed space belongs to the text, never to push-to-talk.
const TYPING = new Set(['INPUT', 'TEXTAREA', 'SELECT']);

/**
 * Should this keydown toggle click-to-talk (start, or send)? Only the space
 * bar, only in a voice interview, only when the talk button works now, not
 * a key held down (the browser repeats keydown: one press, one toggle), and
 * never while focus is in a text field, a <select> or editable text, so
 * typing a space never starts a recording. A focused BUTTON is left alone
 * too: space already clicks that button (the talk button included). Key UP
 * does nothing. `key`: { key, code, repeat, target: { tagName,
 * isContentEditable } }.
 */
export function spaceToggles(key, state) {
  const space = key.code === 'Space' || key.key === ' ';
  if (!space || key.repeat || state.input !== 'voice' || !buttonsFor(state).talk) return false;
  const target = key.target ?? {};
  const tag = String(target.tagName ?? '').toUpperCase();
  return !(TYPING.has(tag) || tag === 'BUTTON' || target.isContentEditable);
}
