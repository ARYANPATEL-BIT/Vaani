/* global process */
/**
 * lectureReport.test.js -- the report side of lecture mode, on the REAL
 * modules. No server, no browser. Run with:
 *   node frontend/src/lecture/lectureReport.test.js
 *
 * Covers: the report-to-view mapping (verdict, stats, topics, questions,
 * open items, silences, notes, a report with failed sections) and the tape
 * strip. Form, time, queue and API tests are in lecture.test.js.
 */

import { OFF_SCHEDULE, OUTCOME_LABEL, buildReportView, segmentAt } from './reportView.js';
import { buildTapeStrip } from './tapeStrip.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// The app passes config.js LECTURE_MAX_SPAN_MIN (180); the tests pass the same.
const MAX = 180;
const view = (report, segs, id) => buildReportView(report, segs, id, { maxOffMin: MAX });

// --- report to view ---
const segments = [
  { id: 1, start_ms: 1000, end_ms: 4000, text: 'Newton first law.' },
  { id: 2, start_ms: 70000, end_ms: 80000, text: 'What is inertia?' },
  { id: 3, start_ms: 90000, end_ms: 99000, text: 'Later.' },
];
const report = {
  timing: { scheduled_minutes: 5, actual_minutes: 6.04, late_minutes: 2.4,
    dead_time: [{ start_ms: 10000, end_ms: 65000 }] },
  topics: [
    { idx: 0, name: 'First law', planned_minutes: 2, actual_minutes: 4, status: 'found', segment_ids: [1] },
    { idx: 1, name: 'Third law', planned_minutes: 2, actual_minutes: 0, status: 'not_found_in_recording', segment_ids: [] },
  ],
  coverage: { found: 1, total: 2, not_found: ['Third law'] },
  note: 'only speech the microphone picked up clearly is analysed',
  off_topic_minutes: 0.4,
  questions: [{ outcome: 'deferred', asked_by: 'student', asked_by_is_guess: true,
    question_segment_ids: [2], answer_segment_ids: [], at_ms: 70000 }],
  open_items: [{ from_lecture_id: 'old', question_segment_ids: [], text: 'Why?', status: 'open' }],
  raised_voice: [{ segment_id: 3, at_ms: 90000, db_over_median: 13.2 }],
  gaps_not_transcribed: [{ start_ms: 100000, end_ms: 130000 }],
  dropped_findings: 2,
  errors: {},
};
const v = view(report, segments, 'this');
assert('late by 2 min', v.headline.punctuality === 'Late by 2 min');
assert('length line', v.headline.length === '6 min of 5 min scheduled');
assert('coverage line', v.headline.coverage === '1 / 2 topics found');
assert('longest bar is 100 percent, planned 50', v.topics[0].actualPct === 100 && v.topics[0].plannedPct === 50);
assert('a topic not found has no click target', v.topics[1].target === null && v.topics[1].statusLabel === 'Not found in the recording');
assert('topics not found are listed', v.notFound[0] === 'Third law');
assert('the report note is passed through', v.note === 'only speech the microphone picked up clearly is analysed');
assert('question text comes from the transcript', v.questions[0].text === 'What is inertia?' && v.questions[0].target === 2);
assert('v0.2 outcome words', OUTCOME_LABEL.answer_found === 'Answer found' && OUTCOME_LABEL.no_answer_found === 'No answer found');
assert('asked_by is shown as a guess', v.questions[0].askedBy === 'student (guess)');
assert('open item from another lecture is marked carried', v.openItems[0].carried === true);
assert('a carried open item has no transcript line to jump to', v.openItems[0].target === null);
const own = view({ ...report, open_items: [{ from_lecture_id: 'this', question_segment_ids: [2], text: 'Q', status: 'open' }] }, segments, 'this');
assert('this lecture\'s own open item is not carried', own.openItems[0].carried === false && own.openItems[0].target === 2);
assert('a silence points at the segment after it', v.silences[0].target === 2 && v.silences[0].label === '00:10 to 01:05');
assert('raised voice is loudness in dB', v.raisedVoice[0].db === 13 && v.raisedVoice[0].target === 3);
assert('notes: untranscribed part and dropped findings', v.notes.length === 2 && v.notes[0].includes('01:40-02:10'));
assert('on time when late_minutes is 0', view({ ...report, timing: { ...report.timing, late_minutes: 0 } }, segments).headline.punctuality === 'On time');
{
  const at = (late) => view({ ...report, timing: { ...report.timing, late_minutes: late } }, segments).headline;
  assert('180 min late is still late', at(180).punctuality === 'Late by 3 h' && at(180).verdict.lead === 'Late by');
  assert('late by minutes: big verdict; late by hours: the smaller one', !at(20).verdict.long && at(179).verdict.long);
  assert('over 180 min late: another day or time, no "Late by"',
    at(181).punctuality === OFF_SCHEDULE && `${at(181).verdict.lead} ${at(181).verdict.accent}` === `${OFF_SCHEDULE}.`);
  assert('over 180 min early: the same', at(-2 * 24 * 60).punctuality === OFF_SCHEDULE && at(-2 * 24 * 60).verdict.long);
  assert('early within 180 min is on time', at(-30).punctuality === 'On time');
}
assert('unknown start: no punctuality', view({ ...report, timing: { ...report.timing, late_minutes: null } }, segments).headline.punctuality === null);
const broken = view({ ...report, topics: null, coverage: null, off_topic_minutes: null, questions: null, open_items: null, errors: { topics: 'LLM failed' } }, segments);
assert('failed sections are null, not crashes', broken.topics === null && broken.questions === null && broken.headline.coverage === null);
assert('section errors are listed', broken.sectionErrors[0] === 'topics: LLM failed');
assert('segmentAt past the end is null', segmentAt(segments, 999999) === null);
assert('verdict: late by, in two parts', v.headline.verdict.lead === 'Late by' && v.headline.verdict.accent === '2 min.');
assert('verdict without a known start falls back to coverage',
  view({ ...report, timing: { ...report.timing, late_minutes: null } }, segments).headline.verdict.lead === '1 / 2 topics');
assert('stats: length, coverage, questions and deferred',
  v.stats.actual === '6 min' && v.stats.scheduled === '5 min' && v.stats.found === 1 && v.stats.questions === 1 && v.stats.deferred === 1);
assert('topic numbers count from 01', v.topics[0].no === '01' && v.topics[1].no === '02');
assert('own open item says where it was deferred', own.openItems[0].from === 'Deferred in this observation, 01:10');

// --- tape strip ---
const JOIN = { joinGapMs: 5000 };
const strip = buildTapeStrip(report, segments, JOIN);
assert('the tape is as long as the last thing on it', strip.totalMs === 130000);
// Segments 2 and 3 are both off the plan, but 10 s apart: not joined.
assert('one block per segment when the pauses are 5 s or more',
  strip.blocks.length === 3 && strip.blocks[0].text === '01' && strip.blocks[1].kind === 'off' && strip.blocks[2].kind === 'off');
assert('a block runs from its own start to its own end, not to the next segment',
  Math.abs(strip.blocks[0].leftPct - (1000 / 130000) * 100) < 1e-9
  && Math.abs(strip.blocks[0].widthPct - (3000 / 130000) * 100) < 1e-9);
assert('a block jumps to its first segment', strip.blocks[0].target === 1 && strip.blocks[1].target === 2);
{
  const t = { idx: 0, name: 'Inertia', segment_ids: [10, 11, 12] };
  const segs = [
    { id: 10, start_ms: 0, end_ms: 10000 },
    { id: 11, start_ms: 14000, end_ms: 20000 }, // 4 s after 10: joined
    { id: 12, start_ms: 25000, end_ms: 30000 }, // 5 s after 11: not joined
  ];
  const b = buildTapeStrip({ timing: {}, topics: [t] }, segs, JOIN).blocks;
  assert('same topic under 5 s apart is one block; 5 s apart is two',
    b.length === 2 && b[0].label === '01 Inertia, 00:00 to 00:20' && b[1].label === '01 Inertia, 00:25 to 00:30');
  const mixed = [segs[0], { id: 99, start_ms: 11000, end_ms: 12000 }, { ...segs[1] }];
  assert('another topic in between keeps the two apart',
    buildTapeStrip({ timing: {}, topics: [t] }, mixed, JOIN).blocks.length === 3);
}
assert('a question pin carries its text and segment', strip.pins[0].target === 2 && strip.pins[0].label.endsWith('What is inertia?'));
assert('a louder mark is loudness only', strip.louds[0].label === 'Louder at 01:30, +13 dB' && strip.louds[0].target === 3);
assert('the ruler steps keep to at most 11 labels', strip.ticks.length <= 11 && strip.ticks[1].label === '00:15');
assert('every other tick is minor, so a narrow strip shows at most 6',
  strip.ticks.every((t, i) => t.minor === (i % 2 === 1)) && strip.ticks.filter((t) => !t.minor).length <= 6);
assert('topics missing: blocks say not matched',
  buildTapeStrip({ ...report, topics: null }, segments, JOIN).blocks[0].label.startsWith('Not matched to the plan'));


console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
