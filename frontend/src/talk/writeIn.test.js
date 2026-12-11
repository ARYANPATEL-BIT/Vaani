/* global process */
/**
 * writeIn.test.js -- the page's own checks before a user.text is sent
 * (writeIn.js), on the REAL module and the REAL limits in turnContracts.js.
 * Run with:  node frontend/src/talk/writeIn.test.js
 */

import { checkWriteIn, isOverLimit, WRITE_IN_NOTES } from './writeIn.js';
import { USER_TEXT_MAX_CHARS, USER_TEXT_MIN_INTERVAL_MS } from '../turnState/turnContracts.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const ok = { text: 'Can you say that again?', turnState: 'idle', lastAcceptedAt: null, now: 10_000 };

assert('a normal message: send', checkWriteIn(ok) === null);
assert('while Vaani thinks: send (it cuts in)', checkWriteIn({ ...ok, turnState: 'thinking' }) === null);
assert('while Vaani speaks: send (it cuts in)', checkWriteIn({ ...ok, turnState: 'speaking' }) === null);

let r = checkWriteIn({ ...ok, text: '   ' });
assert('empty after trimming: refused with no note', r.reason === 'empty' && r.note === null);
assert('no session is not a refusal (useWriteIn opens one)', checkWriteIn({ ...ok, connected: false }) === null);
assert('the camera note is gone', !Object.values(WRITE_IN_NOTES).some((n) => /camera/i.test(n)));
assert('the failed-session note', WRITE_IN_NOTES.sessionFailed === 'Not sent: the session did not open. Send again to retry.');

const long = 'a'.repeat(USER_TEXT_MAX_CHARS + 1);
r = checkWriteIn({ ...ok, text: long });
assert('over the limit: refused', r.reason === 'tooLong');
assert('... with the README words', r.note === 'Over 500 characters. Make it shorter to send.');
assert('exactly the limit: send', checkWriteIn({ ...ok, text: 'a'.repeat(USER_TEXT_MAX_CHARS) }) === null);
assert('the limit counts after trimming, like the server', checkWriteIn({ ...ok, text: `  ${'a'.repeat(USER_TEXT_MAX_CHARS)}  ` }) === null);
assert('isOverLimit: true over, false at the limit', isOverLimit(long) && !isOverLimit('a'.repeat(USER_TEXT_MAX_CHARS)));

r = checkWriteIn({ ...ok, turnState: 'listening' });
assert('while the user speaks: refused', r.reason === 'speaking');
assert('... with the README words', r.note === 'You are speaking. Send it after your turn.');

r = checkWriteIn({ ...ok, lastAcceptedAt: ok.now - (USER_TEXT_MIN_INTERVAL_MS - 1) });
assert('999 ms after the last one: too soon', r.reason === 'tooSoon');
assert('... with the README words', r.note === 'One message a second. Try again in a moment.');
assert('1000 ms after the last one: send', checkWriteIn({ ...ok, lastAcceptedAt: ok.now - USER_TEXT_MIN_INTERVAL_MS }) === null);

assert('the notes are the four README / plan sentences and the refusal', Object.keys(WRITE_IN_NOTES).length === 5);

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
