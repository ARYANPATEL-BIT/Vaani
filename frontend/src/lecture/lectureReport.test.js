/* global process */
/**
 * lectureReport.test.js -- the report side of lecture mode, on the REAL
 * modules. No server, no browser. Run with:
 *   node frontend/src/lecture/lectureReport.test.js
 *
 * Covers: report v3 to view (measured, class summary, feedback, an older
 * report, failed sections), the concept chips, the needs-more-time display
 * rule, and the tape strip (fed report.measured). Form, time, queue and API
 * tests are in lecture.test.js.
 */

import {
  CONCEPT_LABEL, OFF_SCHEDULE, VERDICT_LABEL, buildReportView, conceptChip, expectationsOf, moreTimeOf, segmentAt,
} from './reportView.js';
import { buildTapeStrip } from './tapeStrip.js';
import { formatSeconds } from './timeFormat.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// The app passes config.js LECTURE_MAX_SPAN_MIN (180); the tests pass the same.
const MAX = 180;
const view = (report, id = 'this', segs = []) => buildReportView(report, id, { maxOffMin: MAX }, segs);

// --- report v3 to view ---
const segments = [
  { id: 1, start_ms: 1000, end_ms: 4000, text: 'Newton first law.' },
  { id: 2, start_ms: 70000, end_ms: 80000, text: 'What is inertia?' },
  { id: 3, start_ms: 90000, end_ms: 99000, text: 'Later.' },
];
const concept = (c, status, ids = []) => ({ concept: c, status, segment_ids: ids, ai_generated: true });
const topic = (idx, name, extra) => ({
  idx, name, discovered: false, scope_note: '', actual_minutes: 4, needs_more_time: false, concepts: [], ai_generated: true, ...extra,
});
const qa = {
  question_segment_ids: [2], at_ms: 70000, topic_idx: 0, outcome: 'answer_found', question: 'What is inertia?',
  answer_segment_ids: [3], answer: 'Later.', verdict: 'partly_correct', ai_generated: false,
};
const report = {
  version: 3,
  note: 'only speech the microphone picked up clearly is analysed',
  expectations: { text: 'state and apply the first law', source: 'ai_inferred', ai_generated: true },
  measured: {
    timing: { scheduled_minutes: 5, actual_minutes: 6.04, late_minutes: 2.4 },
    timeline: [],
    pauses: { min_s: 20, count: 1, total_s: 55, items: [{ start_ms: 10000, end_ms: 65000, duration_s: 55 }] },
    topics: [
      { idx: 0, name: 'First law', discovered: false, scope_note: '', actual_minutes: 4, share_of_session_pct: 66.2, segment_ids: [1] },
      { idx: 1, name: 'Third law', discovered: false, scope_note: 'only name it today', actual_minutes: 0, share_of_session_pct: 0, segment_ids: [] },
      { idx: 2, name: 'Friction', discovered: true, scope_note: '', actual_minutes: 2, share_of_session_pct: 33.1, segment_ids: [3] },
    ],
    off_topic_minutes: 0.4,
    questions: [{ outcome: 'answer_found', topic_idx: 0, question_segment_ids: [2], answer_segment_ids: [3], at_ms: 70000 }],
    open_items: [
      { from_lecture_id: 'old', question_segment_ids: [9], text: 'Why?', status: 'open' },
      { from_lecture_id: 'this', question_segment_ids: [2], text: 'Own', status: 'open' },
    ],
    raised_voice: [{ segment_id: 3, at_ms: 90000, db_over_median: 13.2 }],
    gaps_not_transcribed: [{ start_ms: 100000, end_ms: 130000 }],
  },
  class_summary: {
    topics: [
      topic(0, 'First law', {
        needs_more_time: true,
        concepts: [concept('inertia', 'covered', [1]), concept('mass', 'not_covered'), concept('units', 'unverified')],
      }),
      topic(2, 'Friction', { discovered: true, actual_minutes: 2, concepts: [concept('what friction is', 'covered', [3])] }),
    ],
    topics_not_found: ['Third law'],
    assessment_unavailable: [],
    qa: [qa],
  },
  notes: {
    detailed: [{
      topic_idx: 0, topic: 'First law', discovered: false, ai_generated: true,
      sections: [{ heading: 'Inertia', points: ['Objects keep moving.', '[unclear in recording]'], segment_ids: [1], ai_generated: true }],
      questions: [
        { concept: 'inertia', level: 'basic', scope: 'taught', question: 'What is inertia?', key_points: ['a', 'b'], segment_ids: [1], ai_generated: true },
        { concept: 'mass', level: 'scenario', scope: 'beyond', question: 'Push a full cart?', key_points: ['c', 'd'], segment_ids: [], ai_generated: true },
      ],
    }],
    not_taught: {
      not_covered: [{ topic_idx: 0, topic: 'First law', concept: 'mass', what_it_is: 'how much matter', ai_generated: true }],
      planned_for_later: [{ topic_idx: 1, topic: 'Third law', concept: 'action and reaction', ai_generated: true }],
    },
    unavailable: [],
  },
  educator_feedback: {
    needs_more_time: [{ idx: 0, name: 'First law', not_covered: ['mass'], ai_generated: true }],
    answers_to_improve: [{
      question_segment_ids: [2], at_ms: 70000, question: 'What is inertia?', answer_segment_ids: [3], answer: 'Later.',
      verdict: 'partly_correct', explanation: 'half of it', complete_answer_should_include: 'resistance to change', ai_generated: true,
    }],
    deferred_questions: [],
    improvement_tips: [{ topic_idx: 0, topic: 'First law', tip: 'give a bus example', ai_generated: true }],
    overall: { strengths: ['clear', 'calm'], top_improvements: ['more examples'], ai_generated: true },
  },
  llm_calls: 5,
  dropped_findings: 2,
  unverified_concepts: 1,
  errors: {},
};
const v = view(report, 'this', segments);
const m = v.measured;
assert('late by 2 min, and the big verdict', m.punctuality === 'Late by 2 min' && m.verdict.lead === 'Late by' && m.verdict.accent === '2 min.');
assert('length in whole minutes of the scheduled', m.actual === '6 min' && m.scheduled === '5 min');
assert('topics taught / planned: discovered topics are not "planned"', m.taught === 2 && m.planned === 2);
// Delivery (measured): the server's sentences as they are; absent in older reports.
const lines = ['Pace 130 wpm over the session.', "Pace 190 wpm on topic 2 (B), session average 130: faster than this session's average."];
assert('delivery: the server lines, unchanged',
  JSON.stringify(view({ ...report, measured: { ...report.measured, delivery: { lines } } }).measured.delivery.lines) === JSON.stringify(lines));
assert('delivery: none measured -> lines null (the page says not measured)',
  view({ ...report, measured: { ...report.measured, delivery: null } }).measured.delivery.lines === null);
assert('delivery: a report from before the section -> not shown', m.delivery === undefined);
assert('pauses: count, total and the threshold', m.pauses.count === 1 && m.pauses.total === '55 s' && m.pauses.minS === 20);
assert('each pause reads "start to end (length)" and jumps to the line after it',
  m.pauses.items[0].label === '00:10 to 01:05 (55 s)' && m.pauses.items[0].target === 2);
assert('pause lengths: seconds, then minutes and seconds',
  formatSeconds(25) === '25 s' && formatSeconds(85) === '1 min 25 s' && formatSeconds(120) === '2 min');
{
  const older = view({ ...report, notes: undefined, measured: { ...report.measured, pauses: { min_s: 20, count: 1, total_minutes: 0.9 } } });
  assert('a report from before the pause list: total from minutes, no list, no notes',
    older.measured.pauses.total === '54 s' && older.measured.pauses.items.length === 0 && older.study === null);
}
assert('bars are actual time on one scale: the longest is 100 percent', m.topics[0].pct === 100 && m.topics[2].pct === 50);
assert('no planned bar or status in a measured row', !('plannedPct' in m.topics[0]) && !('status' in m.topics[0]));
assert('share of the session is rounded', m.topics[0].share === '66%');
assert('a discovered topic is numbered "+" and marked', m.topics[2].no === '+' && m.topics[2].discovered === true);
assert('a topic with no segments has no click target', m.topics[1].target === null && m.topics[0].target === 1);
assert('off topic minutes', m.offTopic === '0.4 min');
assert('the report note is passed through', v.note === 'only speech the microphone picked up clearly is analysed');
const s = v.summary;
assert('summary: concepts in order, with chip labels and targets',
  s.topics[0].concepts.map((c) => `${c.text}:${c.label}:${c.target}`).join('|') === 'inertia:Covered:1|mass:Not covered:null|units:Unverified:null');
assert('summary: the discovered topic is marked', s.topics[1].discovered && s.topics[1].no === '+');
assert('summary: a topic row jumps to its first measured segment', s.topics[0].target === 1);
assert('summary: topics not found', s.notFound[0] === 'Third law');
assert('summary: no key points any more (the study notes replaced them)', !('keyPoints' in s));
const st = v.study;
assert('study notes: per topic, sections with points, jump to their first line',
  st.topics[0].topic === 'First law' && st.topics[0].sections[0].heading === 'Inertia'
  && st.topics[0].sections[0].points[1] === '[unclear in recording]' && st.topics[0].sections[0].target === 1);
assert('study notes: interview questions per topic, taught and beyond apart',
  st.topics[0].questions.taught[0].items[0].question === 'What is inertia?'
  && st.topics[0].questions.beyond[0].concept === 'mass' && st.topics[0].questions.beyond[0].items[0].level === 'Scenario');
{
  const before = { ...report, notes: { ...report.notes, detailed: report.notes.detailed.map((t) => { const copy = { ...t }; delete copy.questions; return copy; }) } };
  const q = view(before, 'this', segments).study.topics[0].questions;
  assert('a v3 report from before LECTURE API v0.8: no questions, no error', q.taught.length === 0 && q.beyond.length === 0);
}
{
  // LECTURE API v0.9: the teacher's answer, the topic tag, the interview list.
  const withAnswer = {
    ...report,
    completion: { source: 'teacher', topics: [{ idx: 0, name: 'First law', discovered: false, completed: true }] },
    notes: {
      ...report.notes,
      detailed: report.notes.detailed.map((t) => ({
        ...t, completed: true, important_for_interviews: [{ concept: 'momentum', summary: 'p = mv', from_class: false, ai_generated: true }],
      })),
    },
  };
  const s9 = view(withAnswer, 'this', segments).study;
  assert('v0.9: the answer, the tag and the interview list reach the view',
    s9.completion.topics[0].label === 'Completed' && s9.topics[0].completed === true
    && s9.topics[0].important[0].concept === 'momentum');
  assert('before v0.9: no answer, no tag, no interview list',
    st.completion === null && st.topics[0].completed === null && st.topics[0].important.length === 0);
}
assert('not taught: missing concepts with what they are, apart from planned for later',
  st.notCovered[0].concept === 'mass' && st.notCovered[0].whatItIs === 'how much matter'
  && st.later[0].concept === 'action and reaction' && st.later.length === 1);
assert('summary: Q&A has the teacher\'s real answer and the verdict',
  s.qa[0].answer === 'Later.' && s.qa[0].verdictLabel === 'Partly correct' && s.qa[0].outcomeLabel === 'Answer found' && s.qa[0].target === 2);
const f = v.feedback;
assert('feedback: needed more time names the missing concepts', f.moreTime[0].name === 'First law' && f.moreTime[0].missing[0] === 'mass' && f.moreTime[0].target === 1);
assert('feedback: an answer to improve says why and what is missing',
  f.toImprove[0].explanation === 'half of it' && f.toImprove[0].include === 'resistance to change' && f.toImprove[0].outcome === null);
assert('feedback: tips, strengths and top improvements', f.tips[0].tip === 'give a bus example' && f.strengths.length === 2 && f.improvements[0] === 'more examples');
assert('only open items from earlier lectures are "carried"', v.carried.length === 1 && v.carried[0].text === 'Why?');
assert('notes: gap, dropped and unverified', v.notes.length === 3 && v.notes[0].includes('01:40-02:10') && v.notes[2].startsWith('1 concept'));

// --- expectations: typed, inferred, or unavailable ---
assert('inferred expectations are labelled AI-inferred',
  v.expectations.label === 'Expectations (AI-inferred)' && v.expectations.text === 'state and apply the first law' && v.expectations.inferred);
assert('typed expectations are plain', expectationsOf({ text: 'typed bar', source: 'user', ai_generated: false }).label === 'Expectations'
  && !expectationsOf({ text: 'typed bar', source: 'user' }).inferred);
assert('a failed inference says unavailable', expectationsOf({ text: null, source: 'ai_inferred' }).text.startsWith('Unavailable'));

// --- concept chips ---
assert('every concept status has words', CONCEPT_LABEL.covered === 'Covered' && CONCEPT_LABEL.not_covered === 'Not covered'
  && CONCEPT_LABEL.planned_for_later === 'Planned for later' && CONCEPT_LABEL.unverified === 'Unverified');
assert('a chip\'s class is its status', conceptChip('planned_for_later').className === 'lc-chip-planned_for_later'
  && conceptChip('planned_for_later').label === 'Planned for later');
assert('an unknown status shows as it is', conceptChip('new_kind').label === 'new_kind');
assert('verdict words', VERDICT_LABEL.partly_correct === 'Partly correct' && VERDICT_LABEL.not_answered === 'Not answered');

// --- needs more time: the display rule ---
assert('needed more time: the not covered concepts only', moreTimeOf(report.class_summary.topics[0]).join() === 'mass');
assert('no time comment when the flag is false', moreTimeOf(report.class_summary.topics[1]) === null);
assert('planned for later alone never says "more time"',
  moreTimeOf(topic(5, 'x', { needs_more_time: false, concepts: [concept('later', 'planned_for_later')] })) === null);
assert('a flag with nothing not covered shows nothing', moreTimeOf(topic(5, 'x', { needs_more_time: true, concepts: [concept('a', 'covered', [1])] })) === null);
assert('the summary carries the rule per topic', v.summary.topics[0].moreTime.join() === 'mass' && v.summary.topics[1].moreTime === null);

// --- time, older reports and failed sections ---
{
  const at = (late) => view({ ...report, measured: { ...report.measured, timing: { ...report.measured.timing, late_minutes: late } } }).measured;
  assert('on time when late_minutes is 0', at(0).punctuality === 'On time' && at(0).verdict.accent === 'time.');
  assert('180 min late is still late', at(180).punctuality === 'Late by 3 h' && at(180).verdict.long);
  assert('over 180 min: another day or time', at(181).punctuality === OFF_SCHEDULE && at(-2 * 24 * 60).punctuality === OFF_SCHEDULE);
  assert('early within 180 min is on time', at(-30).punctuality === 'On time');
  assert('unknown start: the tape\'s length is the verdict', at(null).verdict.lead === 'Taped' && at(null).punctuality === 'Start time not known');
}
assert('a report v2 (or v1) is "outdated", not drawn wrong', view({ version: 2, measured: {} }).outdated === true && view({}).outdated === true);
{
  const broken = view({
    ...report,
    measured: { ...report.measured, topics: null, off_topic_minutes: null, questions: null, open_items: null },
    class_summary: null,
    educator_feedback: null,
    errors: { structure: 'invalid twice' },
  });
  assert('stage 1 failed: sections are null, not crashes', broken.summary === null && broken.feedback === null && broken.measured.topics === null);
  assert('stage 1 failed: no topic counts', broken.measured.taught === null && broken.measured.planned === null);
  assert('section errors are listed: the part in words, the server text as the detail',
    broken.sectionErrors[0].part === 'Topic structure' && broken.sectionErrors[0].detail === 'invalid twice');
  const noNotes = view({ ...report, educator_feedback: { ...report.educator_feedback, overall: null } });
  assert('stage 3 failed: strengths are null, the study notes stay', noNotes.feedback.strengths === null && noNotes.study.topics.length === 1);
}
assert('segmentAt past the end is null', segmentAt(segments, 999999) === null);

// --- tape strip ---
const JOIN = { joinGapMs: 5000 };
const strip = buildTapeStrip(report.measured, segments, JOIN);
assert('the timeline marks each pause', strip.silences.length === 1 && strip.silences[0].label === 'Pause, 00:10 to 01:05');
assert('the tape is as long as the last thing on it', strip.totalMs === 130000);
// Segment 2 is off topic; segment 3 is the discovered topic, numbered "+".
assert('one block per segment when the pauses are 5 s or more',
  strip.blocks.length === 3 && strip.blocks[0].text === '01' && strip.blocks[1].kind === 'off' && strip.blocks[2].kind === 'topic');
assert('a discovered topic\'s block is "+", named as not in the plan',
  strip.blocks[2].text === '+' && strip.blocks[2].label.startsWith('+ Friction (taught, not in the plan)'));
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
  buildTapeStrip({ ...report.measured, topics: null }, segments, JOIN).blocks[0].label.startsWith('Not matched to the plan'));


console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
