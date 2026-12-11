/* global process */
/**
 * plainError.test.js -- a failure reaches the user as a plain sentence,
 * never as raw backend or provider text, and the raw text goes to
 * console.debug. On the REAL modules; the screens are rendered to HTML by
 * react-dom/server through Vite (as talkPage.test.js does), so what is
 * checked is what a user would get. No server, no browser, no network.
 * Run with:
 *   node frontend/src/api/plainError.test.js
 *
 * Covers: 1. what counts as technical; 2. lecture, history and interview
 * request errors; 3. voice studio request errors; 4. the report's failed
 * parts; 5. conversation (Talk) errors; 6. interview socket notes; 7. the
 * rendered screens: report error panel, report sections on screen and on
 * paper, failed lecture, failed interview.
 */

import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { createElement } from 'react';
import { renderToString } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';
import { looksTechnical, plainOr } from './plainError.js';
import { describe as describeStudio, STUDIO_DOWN, STUDIO_TEMPORARY } from './studioApi.js';
import { describe as describeLecture, FORM_REJECTED, OFFLINE, TEMPORARY } from '../lecture/lectureApi.js';
import { errorParts, partFailed, partName } from '../lecture/reportErrors.js';
import { buildReportView } from '../lecture/reportView.js';
import { TEXT as LECTURE_TEXT } from '../lecture/lectureContent.js';
import { ERROR_DETAILS, UNKNOWN_FAILURE, formatServerError } from '../turnState/turnContracts.js';
import { SESSION_NOTES, TEXT as INTERVIEW_TEXT } from '../interview/interviewContent.js';
import { initialSession, reduce } from '../interview/sessionState.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// Every console.debug call lands here: the raw text must go there, and the
// test should not print it.
const debugged = [];
console.debug = (...args) => debugged.push(args.map((a) => (typeof a === 'string' ? a : JSON.stringify(a))).join(' '));
const logged = (text) => debugged.some((d) => d.includes(text));

const RAW = 'language model request failed: gemini: stream error 503 Service Unavailable';
const RAW_JUDGE = "the model's TopicJudgement reply was invalid twice: reply: Invalid JSON";
const RAW_NOTES = 'groq: 429 rate limited';
// Pieces of raw text a user must never see.
const LEAKS = ['gemini', 'groq', 'stream error', '503', '429', 'TopicJudgement', 'Invalid JSON', 'request failed', 'Details', 'not available', 'step failed'];
const leaks = (text) => LEAKS.filter((l) => text.toLowerCase().includes(l.toLowerCase()));

// --- 1. What counts as technical ---------------------------------------------
console.log('1. technical or plain');
assert('provider names are technical', ['gemini: down', 'Groq said no', 'cerebras', 'OpenRouter 429'].every(looksTechnical));
assert('status codes, exception names and routes are technical',
  ['stream error 503', 'TypeError: x', 'retry with POST .../score.', 'see /api/lectures'].every(looksTechnical));
assert('the backend\'s plain refusals are not',
  ['No audio yet: record or upload first.', 'Audio over 200 MB.', 'Lectures end at 150 minutes.', 'Too noisy: move to a quiet room.']
    .every((t) => !looksTechnical(t)));
assert('plainOr: technical text gives the fallback', plainOr(RAW, 'fallback', 't1') === 'fallback');
assert('plainOr: a plain sentence is kept', plainOr('Say it again.', 'fallback', 't2') === 'Say it again.');
assert('plainOr: the raw text goes to console.debug', logged(RAW));

// --- 2. Lecture, history and interview requests (one describe) -----------------
console.log('2. lecture, history and interview requests');
assert('a server failure (5xx) never shows its text', describeLecture(503, { message: RAW }) === TEMPORARY);
assert('no answer: the connection sentence', describeLecture(null, null) === OFFLINE);
assert('a plain refusal is shown as it is',
  describeLecture(409, { code: 'LECTURE_CONFLICT', message: 'This lecture is finished.' }) === 'This lecture is finished.');
assert('bad audio: a plain sentence, not the decoder\'s text',
  !describeLecture(422, { code: 'LECTURE_BAD_AUDIO', message: 'ffmpeg exited 1: Invalid data found.' }).includes('ffmpeg'));
assert('a failed score: no route in the sentence',
  !describeLecture(409, { code: 'INTERVIEW_SCORE_FAILED', message: 'Scoring failed: retry with POST .../score.' }).includes('POST'));
assert('FastAPI\'s validation detail is not shown', describeLecture(422, { detail: [{ msg: 'field required' }] }) === FORM_REJECTED);
assert('a refusal with raw text gives the plain sentence', describeLecture(400, { message: RAW }) === TEMPORARY);
assert('no status code when the server gave no message', describeLecture(404, null) === TEMPORARY && !/\d/.test(TEMPORARY));
assert('the raw answer goes to console.debug', logged('ffmpeg exited 1'));

// --- 3. Voice studio requests -------------------------------------------------
console.log('3. voice studio requests');
assert('a studio failure with a body: the temporary sentence',
  describeStudio(503, { code: 'STUDIO_GPU_BUSY', message: 'The GPU is out of memory.' }) === STUDIO_TEMPORARY);
assert('the proxy\'s answer with no body: the studio is not available', describeStudio(502, null) === STUDIO_DOWN);
assert('bad audio: no exception text',
  !describeStudio(422, { code: 'STUDIO_BAD_AUDIO', message: 'The voice sample could not be read (ValueError: bad header).' }).includes('ValueError'));
assert('a plain refusal is shown', describeStudio(422, { code: 'STUDIO_LOW_SNR', message: 'Too noisy: move to a quiet room.' }) === 'Too noisy: move to a quiet room.');
assert('no developer advice in the sentences', ![STUDIO_DOWN, STUDIO_TEMPORARY].some((s) => /studio\/|learning document|reload/i.test(s)));

// --- 4. The report's failed parts ---------------------------------------------
console.log('4. report parts');
assert('the agreed sentence',
  partFailed('Study notes for "Friction"') === 'Study notes for "Friction" couldn\'t be made right now. This is usually temporary.');
assert('an unknown key reads as part of the report, not as the key', partName('summary.x', new Map()) === 'Part of this report');
assert('the raw text is still kept for the debug log', errorParts({ 'notes.0': RAW }, [{ idx: 0, name: 'Friction' }])[0].detail === RAW);

// --- 5. Conversation (Talk) errors ---------------------------------------------
console.log('5. conversation errors');
assert('no code or technical word in any sentence',
  Object.entries(ERROR_DETAILS).every(([code, s]) => !s.includes(code) && !looksTechnical(s) && !/model|provider|bytes|kHz|gateway|guardrail/i.test(s)));
assert('LLM_FAILED: plain, whatever the server said', !formatServerError('LLM_FAILED', RAW).includes('gemini'));
assert('an unknown code with raw text: the fallback', formatServerError('NEW_CODE', RAW) === UNKNOWN_FAILURE);
assert('an unknown code with a plain sentence: that sentence', formatServerError('NEW_CODE', 'Try a shorter question.') === 'Try a shorter question.');

// --- 6. Interview socket notes ---------------------------------------------------
console.log('6. interview notes');
const errorNote = (code, message) => reduce(initialSession('voice'), { type: 'server', msg: { type: 'error', code, message } }).note;
assert('a known code: its plain note', errorNote('ASR_FAILED', 'could not hear that') === SESSION_NOTES.ASR_FAILED);
assert('the server text is never the note', errorNote('BAD_MESSAGE', 'user.text sent too soon: wait 1000 ms') === SESSION_NOTES.BAD_MESSAGE);
assert('an unknown code: the general note', errorNote('LLM_FAILED', RAW) === SESSION_NOTES.other);

// --- 7. The rendered screens -----------------------------------------------------
console.log('7. rendered screens');
// A failed report: the stored fixture with three failed parts, as the
// backend writes them (one topic's notes, one topic's assessment, stage 3).
const fixture = fileURLToPath(new URL('../../../docs/findings/lecture-mode/report_v3_notes_20261206.json', import.meta.url));
const report = JSON.parse(await readFile(fixture, 'utf8'));
report.errors = { 'notes.1': RAW, 'assessment.2': RAW_JUDGE, notes: RAW_NOTES };
report.notes.detailed = report.notes.detailed.filter((t) => t.topic_idx !== 1);
report.notes.unavailable = ["Newton's second law"];
report.class_summary.topics = report.class_summary.topics.filter((t) => t.idx !== 2);
report.class_summary.assessment_unavailable = ["Newton's third law"];
report.educator_feedback.overall = null;
const view = buildReportView(report, 'fixture', { maxOffMin: 180 });

// renderToString escapes quotes; undo that so sentences compare as written.
const unescape = (html) => html.replaceAll('&quot;', '"').replaceAll('&#x27;', "'").replaceAll('&amp;', '&');
globalThis.document = { documentElement: { dataset: {} } };
const vite = await createServer({
  root: fileURLToPath(new URL('../..', import.meta.url)),
  server: { middlewareMode: true },
  appType: 'custom',
  logLevel: 'silent',
});
try {
  const load = async (path) => (await vite.ssrLoadModule(path)).default;
  const render = (Component, props) => unescape(renderToString(
    createElement(MemoryRouter, null, createElement(Component, props))));

  const panel = render(await load('/src/lecture/SectionErrors.jsx'), { parts: view.sectionErrors });
  assert('report panel: one plain sentence per failed part',
    panel.includes(partFailed('Study notes for "Newton\'s second law"'))
    && panel.includes(partFailed('Assessment of "Newton\'s third law"'))
    && panel.includes(partFailed('Strengths and improvements')));
  assert('report panel: no raw text and no Details toggle', leaks(panel).length === 0 && !panel.includes('<details'));

  const Notes = await load('/src/lecture/ReportNotes.jsx');
  const Summary = await load('/src/lecture/ReportSummary.jsx');
  const Feedback = await load('/src/lecture/ReportFeedback.jsx');
  const notes = [render(Notes, { study: view.study }), render(Notes, { study: view.study, print: true })].join('\n');
  const sections = [notes, render(Summary, { summary: view.summary }), render(Feedback, { feedback: view.feedback })].join('\n');
  assert('report sections, on screen and on paper: no failure text', leaks(sections).length === 0);
  // Only that topic's NOTES failed: its notes heading is absent (it is
  // still named elsewhere, e.g. in the class summary).
  assert('... and the topic whose notes failed has no notes heading, while the others do',
    !notes.includes(">Newton's second law") && notes.includes(">Newton's first law"));

  const FailedScreen = await load('/src/lecture/FailedScreen.jsx');
  const lecturePage = render(FailedScreen, { lecture: { id: 'x', error: RAW, topics: [] }, onBack: () => {}, onNew: () => {} });
  assert('failed lecture: the plain sentence, not the server\'s text',
    lecturePage.includes(LECTURE_TEXT.failed.message) && leaks(lecturePage).length === 0);

  const StatusScreen = await load('/src/interview/StatusScreen.jsx');
  const interviewPage = render(StatusScreen, {
    screen: 'score_failed', lamp: { tone: 'off', text: 'Off air' }, title: INTERVIEW_TEXT.scoreFailed.title,
    said: INTERVIEW_TEXT.scoreFailed.message, raw: `scoring failed: ${RAW}`,
  });
  assert('failed interview: the plain sentence, not the server\'s text',
    interviewPage.includes(INTERVIEW_TEXT.scoreFailed.message) && leaks(interviewPage).length === 0);
} finally {
  await vite.close();
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
