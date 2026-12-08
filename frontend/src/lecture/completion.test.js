/* global process */
/**
 * completion.test.js -- "Which topics did you complete?" (LECTURE API v0.9)
 * on the REAL modules. No server, no browser, no React. Run with:
 *   node frontend/src/lecture/completion.test.js
 *
 * Covers: the checklist's state and request body, the countdown, the two
 * API calls (with a fake fetch), and how the report shows the answer,
 * including a report from before v0.9.
 */

import {
  SOURCE_TEXT, completionBody, completionOf, emptyChoice, formatLeft, isWaiting, secondsLeft, stateLabel, toggleTopic,
} from './completion.js';
import { answerCompletion, finishLecture } from './lectureApi.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// --- the checklist ---
const topics = [{ idx: 0, name: 'First law' }, { idx: 1, name: 'Second law' }, { idx: 2, name: 'Third law' }];
const none = emptyChoice(topics);
assert('every topic starts unticked (not completed)', none.length === 3 && none.every((on) => !on));
const one = toggleTopic(none, 1);
assert('a tick changes that topic only, in a new array', one[1] && !one[0] && !one[2] && one !== none && !none[1]);
assert('a second tick unticks it', !toggleTopic(one, 1)[1]);
assert('the body lists the ticked indexes', JSON.stringify(completionBody(toggleTopic(one, 2))) === '{"completed_topics":[1,2]}');
assert('nothing ticked sends an empty list (all continue next class)', completionBody(none).completed_topics.length === 0);

// --- the countdown ---
const deadline = '2026-12-08T10:05:00+00:00';
const at = Date.parse('2026-12-08T10:00:01+00:00');
assert('seconds left, rounded up', secondsLeft(deadline, at) === 299);
assert('never below zero once the deadline has passed', secondsLeft(deadline, at + 600000) === 0);
assert('shown as m:ss', formatLeft(299) === '4:59' && formatLeft(5) === '0:05');
assert('waiting only while the server says so',
  isWaiting({ completion: { state: 'waiting', deadline } }) && !isWaiting({ completion: null }) && !isWaiting(null));

// --- the API calls ---
const sent = [];
const fakeFetch = async (path, options) => {
  sent.push({ path, options });
  return { ok: true, status: 202, json: async () => ({ status: 'processing' }) };
};
await finishLecture('L1', { fetchFn: fakeFetch });
await finishLecture('L1', { completion: { completed_topics: [0] }, fetchFn: fakeFetch });
await answerCompletion('L1', { skip: true }, { fetchFn: fakeFetch });
assert('finish without an answer sends no body (the server waits)', sent[0].options.body === undefined);
assert('finish from the upload form carries the answer',
  sent[1].options.body === '{"completed_topics":[0]}' && sent[1].options.headers['Content-Type'] === 'application/json');
assert('skip goes to /completion', sent[2].path === '/api/lectures/L1/completion' && sent[2].options.body === '{"skip":true}');

// --- the report ---
const view = completionOf({
  source: 'timeout',
  topics: [
    { idx: 0, name: 'First law', discovered: false, completed: true },
    { idx: 2, name: 'Friction', discovered: true, completed: false },
  ],
});
assert('the source in words', view.source === SOURCE_TEXT.timeout);
assert('each topic tagged', view.topics[0].label === 'Completed' && view.topics[1].label === 'Continues next class'
  && view.topics[1].discovered);
assert('a report from before v0.9: nothing to show', completionOf(undefined) === null);
assert('labels', stateLabel(true) === 'Completed' && stateLabel(false) === 'Continues next class');

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
