/* global process */
/**
 * history.test.js -- the history page's pure logic and its API calls, on the
 * REAL modules with a fake fetch. No server, no browser. Run with:
 *   node frontend/src/history/history.test.js
 */

import { deleteConversation, getConversation, listHistory } from './historyApi.js';
import { PRIVACY_NOTE, TABS, chatOf, conversationRow, interviewRow, lectureRow, nextOffset } from './historyView.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// --- rows ---
const conv = conversationRow({
  id: 's1', started_at: '2026-12-06T10:00:00.000Z', persona: 'default', mode: 'ptt', turn_count: 1, first_line: 'hello',
});
assert('conversation row: mode in words, turns counted, first line kept',
  conv.mode === 'Push to talk' && conv.turns === '1 turn' && conv.firstLine === 'hello' && conv.when.includes('2026'));
assert('two turns are plural', conversationRow({ started_at: '2026-12-06T10:00:00Z', mode: 'vad', turn_count: 2 }).turns === '2 turns');
const lec = lectureRow({ id: 'l1', title: 'Newton', subject: 'Physics', status: 'ready', scheduled_start: '2026-12-06T10:00' });
assert('lecture row: title and the status chip words', lec.title === 'Newton' && lec.statusLabel === 'Ready');
assert('two tabs: conversations, lectures (interviews hidden on dev)', TABS.map((t) => t.id).join() === 'conversations,lectures');
const ivItem = {
  id: 'iv1', state: 'scored', mode: 'multi', input: 'text', score_pct: 62.5, created_at: '2026-12-08T10:00:00Z',
  question_count: 9, lectures: ["Newton's laws", 'Friction'],
};
const iv = interviewRow(ivItem);
assert('interview row: the lectures it drew on, questions, mode and input',
  iv.title === "Newton's laws · Friction" && iv.detail === '9 questions · several lectures · text' && iv.when.includes('2026'));
assert('a scored interview shows its score on a solid chip', iv.chipLabel === '62.5%' && iv.chip === 'lc-chip-ready');
const planned = interviewRow({ ...ivItem, state: 'planned', score_pct: null, mode: 'single', question_count: 1 });
assert('before scoring: the state in words, one question singular',
  planned.chipLabel === 'Planned' && planned.chip === 'lc-chip-processing' && planned.detail.startsWith('1 question · one lecture'));
assert('a failed plan or scoring is red',
  interviewRow({ ...ivItem, state: 'plan_failed' }).chip === 'lc-chip-failed' && interviewRow({ ...ivItem, state: 'score_failed' }).chipLabel === 'Not scored');
assert('the privacy line says saved and deletable', PRIVACY_NOTE.includes('saved') && PRIVACY_NOTE.includes('delete'));

// --- the chat ---
const chat = chatOf({
  turns: [
    { turn_index: 1, user_text: 'kya haal hai', reply: 'Theek hai.', outcome: 'replied', input: 'voice' },
    { turn_index: 2, user_text: 'typed this', reply: 'Half a rep', outcome: 'cut', input: 'text' },
    { turn_index: 3, user_text: null, reply: null, outcome: 'empty', input: 'voice' },
  ],
});
assert('chat: you then Vaani, in order', chat.map((b) => b.who).join() === 'you,vaani,you,vaani');
assert('chat: the full reply text', chat[1].text === 'Theek hai.');
assert('chat: a typed turn and a cut reply say so', chat[2].note === 'Typed' && chat[3].note === 'Cut off when you spoke');
assert('chat: a turn with no words makes no bubble', chat.length === 4);

// --- paging ---
assert('next page starts after this one', nextOffset({ offset: 0, items: [1, 2], total: 5 }) === 2);
assert('no next page after the last', nextOffset({ offset: 4, items: [1], total: 5 }) === null);

// --- the calls, with a fake fetch ---
const seen = [];
const fakeFetch = (status, body) => async (url, options) => {
  seen.push([url, options.method]);
  return { ok: status < 300, status, json: async () => body };
};
{
  const res = await listHistory('lectures', 20, { fetchFn: fakeFetch(200, { lectures: { items: [], total: 0 } }) });
  assert('list asks for one kind from an offset', seen.at(-1)[0] === '/api/history?kind=lectures&offset=20' && res.error === null);
  await getConversation('a b', { fetchFn: fakeFetch(200, {}) });
  assert('one conversation: id escaped', seen.at(-1)[0] === '/api/history/conversations/a%20b' && seen.at(-1)[1] === 'GET');
  const gone = await deleteConversation('s1', {
    fetchFn: fakeFetch(404, { type: 'error', code: 'HISTORY_NOT_FOUND', message: 'No such conversation.' }),
  });
  assert('delete: DELETE, and a 404 shows the server\'s words', seen.at(-1)[1] === 'DELETE' && gone.error === 'No such conversation.');
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
