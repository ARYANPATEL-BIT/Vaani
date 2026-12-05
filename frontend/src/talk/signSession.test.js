/* global process */
/**
 * signSession.test.js -- the Sign panel's session decisions (signSession.js).
 *
 * Covers: when the camera going live (or a Send with the camera off) opens
 * a session, every case of the
 * mic step (Sign off, mic off, a held press, a closing press, a spoken turn
 * still open, the normal stop), and when closing Sign ends the session.
 *
 * Run with:
 *   node frontend/src/talk/signSession.test.js
 */

import { sessionOnSignStart, micStep, sessionOnSignClose } from './signSession.js';

let passed = 0;
let failed = 0;

function assert(description, condition) {
  if (condition) {
    passed += 1;
    console.log(`  ok   ${description}`);
  } else {
    failed += 1;
    console.log(`  FAIL ${description}`);
  }
}

console.log('sessionOnSignStart');
assert('no session: open one', sessionOnSignStart({ wsStatus: 'disconnected' }) === 'open');
assert('after a failed session: open one', sessionOnSignStart({ wsStatus: 'error' }) === 'open');
assert('session ready (Talk was pressed first): keep it', sessionOnSignStart({ wsStatus: 'ready' }) === 'keep');
assert('still connecting: keep, do not open a second', sessionOnSignStart({ wsStatus: 'connecting' }) === 'keep');
assert('socket open, waiting for session.started: keep', sessionOnSignStart({ wsStatus: 'connected' }) === 'keep');
assert('Send with the camera off, then the camera goes live: one session, not two',
  sessionOnSignStart({ wsStatus: 'disconnected' }) === 'open' && sessionOnSignStart({ wsStatus: 'connecting' }) === 'keep');

console.log('micStep');
const base = { signOn: true, micOn: true, turnState: 'idle', pressState: 'idle' };
assert('Sign off: leave the mic alone', micStep({ ...base, signOn: false }) === 'none');
assert('mic already off (a signing session): nothing', micStep({ ...base, micOn: false }) === 'none');
assert('Sign on, agent idle: stop the mic', micStep(base) === 'stop');
assert('Sign on, agent thinking: stop the mic', micStep({ ...base, turnState: 'thinking' }) === 'stop');
assert('Sign on, agent speaking: stop the mic (playback is separate)', micStep({ ...base, turnState: 'speaking' }) === 'stop');
assert('a spoken turn is open: wait for it to end', micStep({ ...base, turnState: 'listening' }) === 'wait');
assert('a ptt press is held: end it with ptt.end', micStep({ ...base, turnState: 'listening', pressState: 'holding' }) === 'endPress');
assert('a ptt press is closing: wait', micStep({ ...base, turnState: 'listening', pressState: 'stopping' }) === 'wait');
assert('press closed, turn gone to thinking: stop', micStep({ ...base, turnState: 'thinking', pressState: 'idle' }) === 'stop');

console.log('sessionOnSignClose');
assert('session ready: end it', sessionOnSignClose({ wsStatus: 'ready' }) === 'end');
assert('still connecting: end it', sessionOnSignClose({ wsStatus: 'connecting' }) === 'end');
assert('no session (camera never went live, nothing sent): nothing', sessionOnSignClose({ wsStatus: 'disconnected' }) === 'none');
assert('session already failed: nothing', sessionOnSignClose({ wsStatus: 'error' }) === 'none');

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
