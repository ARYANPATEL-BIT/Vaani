/* global process */
/**
 * sessionState.test.js -- the live interview's rules (sessionState.js), on
 * message sequences as the server sends them (docs/contracts.md 2.11).
 * No React, no socket. Run with:
 *   node frontend/src/interview/sessionState.test.js
 *
 * Covers: the phases (greeting, a spoken piece, a typed piece, a press that
 * cuts the interviewer, a button, the end, a dropped socket); the answer so
 * far; judging and the follow-up (what may be pressed, what is shown); an
 * auto-split and a drop while recording; the space bar toggling; "Question 3 of 9" and "Finish"; which buttons work when; and the
 * space bar (voice only, never from a text field or editable text).
 */

import {
  buttonsFor, initialSession, isLast, questionLabel, reduce, spaceToggles,
} from './sessionState.js';
import { SESSION_NOTES } from './interviewContent.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const server = (msg) => ({ type: 'server', msg });
const turn = (state) => server({ type: 'turn.state', state, turn_id: 't' });
const play = (state, events) => events.reduce(reduce, state);
const QUESTION = (index, total = 3) => server({ type: 'interview.question', index, total, text: `Question text ${index}` });

// The agent opens the session: thinking, question 0, its words, speaking, idle.
const GREETING = [
  server({ type: 'session.started', mode: 'ptt' }), turn('thinking'), QUESTION(0),
  server({ type: 'agent.text', delta: 'Hi. ' }), server({ type: 'agent.text', delta: 'Question one?' }),
  turn('speaking'), server({ type: 'agent.done' }), turn('idle'),
];

// --- phases ---
const voice = initialSession('voice');
assert('a new session is connecting, with nothing pressable', voice.phase === 'connecting'
  && Object.entries(buttonsFor(voice)).every(([k, v]) => k === 'nextLabel' || v === false));
{
  const speaking = play(voice, GREETING.slice(0, 6));
  assert('the greeting is the interviewer speaking, with its words as the caption',
    speaking.phase === 'speaking' && speaking.said === 'Hi. Question one?');
  const ready = play(voice, GREETING);
  assert('idle after the greeting: ready, question 1 open', ready.phase === 'ready' && ready.index === 0);
  assert('"Question 1 of 3"', questionLabel(ready) === 'Question 1 of 3' && questionLabel(voice) === null);

  // A spoken piece: press, release, then the server's turn for it.
  const recording = reduce(ready, { type: 'press.start' });
  assert('press: recording', recording.phase === 'recording');
  const stillRecording = play(recording, [turn('listening')]);
  assert('the server\'s listening keeps it recording', stillRecording.phase === 'recording');
  const released = play(stillRecording, [{ type: 'press.end' }, turn('thinking')]);
  assert('release: transcribing, and the server\'s thinking is the transcription, not the interviewer',
    released.phase === 'transcribing');
  const added = play(released, [server({ type: 'transcript.final', text: 'mass' }),
    server({ type: 'interview.answer', index: 0, text: 'inertia depends on mass' }), turn('idle')]);
  assert('the piece lands in "your answer so far", then ready', added.answer === 'inertia depends on mass' && added.phase === 'ready');
  const second = play(added, [{ type: 'press.start' }, { type: 'press.end' }, turn('listening'), turn('thinking'),
    server({ type: 'interview.answer', index: 0, text: 'inertia depends on mass and more mass means more inertia' }), turn('idle')]);
  assert('a second piece: the WHOLE answer so far replaces the old one',
    second.answer === 'inertia depends on mass and more mass means more inertia');

  // A press while the interviewer speaks: it cuts the speech (cancelling).
  const cut = play(ready, [turn('thinking'), turn('speaking'), { type: 'press.start' }, turn('cancelling'), turn('listening')]);
  assert('a press cutting the interviewer stays recording through cancelling', cut.phase === 'recording');

  // An auto-split (talkControl.js): the server ends one piece and opens the
  // next while the student goes on talking. The page stays "recording".
  const split = play(recording, [turn('thinking'), turn('cancelling'), turn('listening'), turn('idle')]);
  assert('an auto-split\'s server turns (thinking, cancelling, listening, even idle) keep it recording',
    split.phase === 'recording');

  // The socket drops while recording: dropped, and nothing after changes it.
  const dropped = play(recording, [{ type: 'closed' }, { type: 'press.end' }, turn('idle')]);
  assert('a drop while recording: dropped, and the press ending after it changes nothing',
    dropped.phase === 'dropped' && Object.values(buttonsFor(dropped)).every((v) => v === false || typeof v === 'string'));

  // A button: waiting until its turn speaks or ends.
  const waiting = reduce(added, { type: 'command.sent' });
  assert('a button sent: waiting, nothing else pressable', waiting.phase === 'waiting'
    && !buttonsFor(waiting).next && !buttonsFor(waiting).talk && !buttonsFor(waiting).end);
  assert('its thinking keeps it waiting', play(waiting, [turn('thinking')]).phase === 'waiting');
  const nextQ = play(waiting, [turn('thinking'), QUESTION(1), turn('speaking')]);
  assert('the next question: speaking, answer and hint cleared', nextQ.phase === 'speaking'
    && nextQ.index === 1 && nextQ.answer === '' && nextQ.hint === null);
  const redo = play(added, [{ type: 'command.sent' }, turn('thinking'), server({ type: 'interview.answer', index: 0, text: '' }), turn('idle')]);
  assert('redo clears the answer so far', redo.answer === '' && redo.phase === 'ready');
  const hinted = play(added, [{ type: 'command.sent' }, turn('thinking'),
    server({ type: 'interview.hint', index: 0, text: 'think of mass' }), turn('speaking'), turn('idle')]);
  assert('a hint is kept, and a second hint is not offered', hinted.hint === 'think of mass' && !buttonsFor(hinted).hint);

  // The end, and a drop.
  const ended = play(added, [server({ type: 'interview.ended', reason: 'completed', answered: 1, total: 3 })]);
  assert('interview.ended: ended, with its reason', ended.phase === 'ended' && ended.endReason === 'completed');
  assert('after the end nothing changes it: no drop, no buttons',
    reduce(ended, { type: 'closed' }).phase === 'ended' && play(ended, [turn('idle')]).phase === 'ended'
    && !buttonsFor(ended).next && !buttonsFor(ended).end);
  assert('a socket closed before the end: dropped', reduce(added, { type: 'closed' }).phase === 'dropped');
  const errored = play(released, [server({ type: 'error', code: 'ASR_FAILED', message: 'could not hear that' }), turn('idle')]);
  assert('an error is a plain note, never fatal; then ready', errored.note === SESSION_NOTES.ASR_FAILED && errored.phase === 'ready');
  const tooSoon = play(reduce(added, { type: 'text.sent' }),
    [server({ type: 'error', code: 'BAD_MESSAGE', message: 'user.text sent too soon: wait 1000 ms between messages' })]);
  assert('a refused piece (BAD_MESSAGE, no turn follows): ready again, a plain reason',
    tooSoon.phase === 'ready' && tooSoon.note === SESSION_NOTES.BAD_MESSAGE);
  const refusedButton = play(reduce(added, { type: 'command.sent' }), [server({ type: 'error', code: 'BAD_MESSAGE', message: 'busy' })]);
  assert('a refused button: ready again', refusedButton.phase === 'ready');
  assert('another error keeps the phase (its turn still ends with idle)',
    play(released, [server({ type: 'error', code: 'ASR_FAILED', message: 'x' })]).phase === 'transcribing');
  assert('a stale answer for another question is ignored',
    play(added, [server({ type: 'interview.answer', index: 2, text: 'x' })]).answer === 'inertia depends on mass');
}

// --- a typed interview ---
{
  const text = play(initialSession('text'), GREETING);
  assert('typed: the text box works, push-to-talk does not', buttonsFor(text).type && !buttonsFor(text).talk);
  const sent = reduce(text, { type: 'text.sent' });
  assert('a typed piece: transcribing (being added) until idle', sent.phase === 'transcribing'
    && play(sent, [turn('listening'), turn('thinking')]).phase === 'transcribing');
}

// --- button rules ---
{
  const ready = play(voice, GREETING);
  const b = buttonsFor(ready);
  assert('ready: next, skip, hint, replay, end; no redo with no answer', b.next && b.skip && b.hint && b.replay && b.end && !b.redo);
  const rec = buttonsFor(reduce(play(ready, [server({ type: 'interview.answer', index: 0, text: 'some' })]), { type: 'press.start' }));
  assert('while recording: redo, hint, skip and replay are off', !rec.redo && !rec.skip && !rec.hint && !rec.replay);
  assert('while recording: next (finish) and end work (the recording is sent first), and talk (to send)',
    rec.next && rec.end && rec.talk);
  const lastRec = buttonsFor(reduce(play(voice, [...GREETING, QUESTION(2)]), { type: 'press.start' }));
  assert('on the last question, "Finish" works while recording', lastRec.next && lastRec.nextLabel === 'Finish');
  const tr = buttonsFor(play(ready, [{ type: 'press.start' }, { type: 'press.end' }]));
  assert('and while transcribing', !tr.next && !tr.skip && !tr.talk);
  const speaking = buttonsFor(play(voice, GREETING.slice(0, 6)));
  assert('while the interviewer speaks: talk and next work (they cut it)', speaking.talk && speaking.next);
  const last = play(voice, [...GREETING, QUESTION(2)]);
  assert('"Next" on every question, "Finish" on the last', buttonsFor(play(voice, GREETING)).nextLabel === 'Next'
    && isLast(last) && buttonsFor(last).nextLabel === 'Finish');
}

// --- follow-ups: judging, then one follow-up ---
{
  const answered = play(initialSession('text'), [...GREETING, server({ type: 'interview.answer', index: 0, text: 'about motion' })]);
  const sent = reduce(answered, { type: 'command.sent' });
  const judging = play(sent, [turn('thinking'), server({ type: 'interview.judging', index: 0 })]);
  assert('interview.judging: "Thinking…"', judging.phase === 'judging');
  const b = buttonsFor(judging);
  assert('while judging only End works: no next, redo, skip, hint, replay or typing',
    b.end && !b.next && !b.redo && !b.skip && !b.hint && !b.replay && !b.type && !b.talk);
  const okay = play(judging, [server({ type: 'agent.text', delta: 'Okay. ' }), turn('speaking')]);
  assert('"Okay." spoken while judging: still judging', okay.phase === 'judging');
  const asked = play(okay, [server({ type: 'interview.follow_up', index: 0, text: 'And when nothing pushes it?' })]);
  assert('the follow-up: shown, the first answer kept, the answer so far starts again',
    asked.followUp === 'And when nothing pushes it?' && asked.firstAnswer === 'about motion' && asked.answer === '');
  assert('the follow-up is spoken: speaking, not judging', asked.phase === 'speaking');
  const ready = play(asked, [server({ type: 'agent.done' }), turn('idle')]);
  assert('after the follow-up: next, skip and hint work again; redo needs a follow-up answer',
    buttonsFor(ready).next && buttonsFor(ready).skip && buttonsFor(ready).hint && !buttonsFor(ready).redo);
  const more = play(ready, [{ type: 'text.sent' }, turn('listening'), turn('thinking'),
    server({ type: 'interview.answer', index: 0, text: 'it keeps going' }), turn('idle')]);
  assert('interview.answer now fills the follow-up\'s answer, the first answer stays',
    more.answer === 'it keeps going' && more.firstAnswer === 'about motion' && buttonsFor(more).redo);
  const next = play(more, [{ type: 'command.sent' }, turn('thinking'), QUESTION(1),
    server({ type: 'agent.text', delta: 'Question text 1' }), turn('speaking')]);
  assert('the next question clears the follow-up and the first answer',
    next.followUp === null && next.firstAnswer === '' && next.answer === '' && next.index === 1);

  // Complete, or a judge failure: the next question straight after judging.
  const movedOn = play(judging, [server({ type: 'agent.text', delta: 'Okay. ' }), turn('speaking'), QUESTION(1)]);
  assert('judged complete: the next question is spoken, judging is over',
    movedOn.phase === 'speaking' && movedOn.index === 1 && movedOn.followUp === null);
  // End pressed while judging: the turn is cut, the end runs.
  const ending = play(reduce(judging, { type: 'command.sent' }), [turn('cancelling'), turn('thinking')]);
  assert('End while judging: waiting for the end, judging is over', ending.phase === 'waiting');
  const cut = play(judging, [turn('cancelling')]);
  assert('a judge cut any other way is no longer judging', cut.phase === 'speaking');
  assert('a judging message for another question is ignored',
    reduce(answered, server({ type: 'interview.judging', index: 5 })).phase === answered.phase);
}

// --- the space bar ---
{
  const ready = play(voice, GREETING);
  const key = (tagName, extra = {}) => ({ key: ' ', code: 'Space', repeat: false, target: { tagName, isContentEditable: false }, ...extra });
  const recording = reduce(ready, { type: 'press.start' });
  assert('space on the page starts click-to-talk in a voice interview', spaceToggles(key('BODY'), ready));
  assert('and space again sends it (toggles while recording)', spaceToggles(key('BODY'), recording));
  assert('a held key repeating does not toggle it again', !spaceToggles(key('BODY', { repeat: true }), ready)
    && !spaceToggles(key('BODY', { repeat: true }), recording));
  assert('never in a typed interview', !spaceToggles(key('BODY'), play(initialSession('text'), GREETING)));
  assert('never from a text input', !spaceToggles(key('INPUT'), ready) && !spaceToggles(key('INPUT'), recording));
  assert('never from a textarea', !spaceToggles(key('TEXTAREA'), ready));
  assert('never from editable text', !spaceToggles(key('DIV', { target: { tagName: 'DIV', isContentEditable: true } }), ready));
  assert('never from a focused button (space clicks that button)', !spaceToggles(key('BUTTON'), ready));
  assert('another key does not toggle it', !spaceToggles(key('BODY', { key: 'a', code: 'KeyA' }), ready));
  assert('not while talking is off (waiting for a button)', !spaceToggles(key('BODY'), reduce(ready, { type: 'command.sent' })));
  assert('not while judging', !spaceToggles(key('BODY'), play(ready, [{ type: 'command.sent' }, server({ type: 'interview.judging', index: 0 })])));
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
