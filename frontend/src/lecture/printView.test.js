/* global process */
/**
 * printView.test.js -- the report's failed parts (reportErrors.js) and its
 * two PDFs (printView.js), on the REAL modules and a real report view. No
 * server, no browser. Run with:
 *   node frontend/src/lecture/printView.test.js
 *
 * Covers: each error key named in words with the server text kept as the
 * detail (for console.debug); which PDF ?print= opens (the old ?print=1
 * included); the sections of each PDF; and a failed stage or an older
 * report's missing parts marked not ok (PrintReport.jsx leaves them out).
 */

import { PRINTS, available, printKind, printSections } from './printView.js';
import { errorParts, partFailed, partName } from './reportErrors.js';
import { buildReportView } from './reportView.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const view = (report) => buildReportView(report, 'this', { maxOffMin: 180 });
const question = (q) => ({ concept: 'inertia', level: 'basic', scope: 'taught', question: q, key_points: ['a', 'b'], segment_ids: [1], ai_generated: true });
const REPORT = {
  version: 3,
  note: 'only speech the microphone picked up clearly is analysed',
  expectations: { text: 'state the first law', source: 'user', ai_generated: false },
  measured: {
    timing: { scheduled_minutes: 5, actual_minutes: 6, late_minutes: 0 },
    timeline: [],
    pauses: { min_s: 20, count: 0, total_s: 0, items: [] },
    topics: [
      { idx: 0, name: 'First law', discovered: false, scope_note: '', actual_minutes: 4, share_of_session_pct: 66, segment_ids: [1] },
      { idx: 1, name: 'Friction', discovered: true, scope_note: '', actual_minutes: 2, share_of_session_pct: 33, segment_ids: [3] },
    ],
    off_topic_minutes: 0,
    questions: [],
    open_items: [],
    delivery: { lines: ['Pace 130 wpm over the session.'] },
  },
  class_summary: { topics: [], topics_not_found: [], assessment_unavailable: [], qa: [] },
  notes: {
    detailed: [{
      topic_idx: 0, topic: 'First law', discovered: false, ai_generated: true,
      sections: [{ heading: 'Inertia', points: ['Objects keep moving.'], segment_ids: [1], ai_generated: true }],
      questions: [question('What is inertia?')],
    }],
    not_taught: { not_covered: [], planned_for_later: [] },
    unavailable: [],
  },
  educator_feedback: {
    needs_more_time: [], answers_to_improve: [], deferred_questions: [], improvement_tips: [],
    overall: { strengths: ['clear', 'calm'], top_improvements: [], ai_generated: true },
  },
  llm_calls: 5, dropped_findings: 0, unverified_concepts: 0, errors: {},
};

// --- failed parts on the report page ---
{
  const parts = errorParts({
    'assessment.1': "the model's TopicJudgement reply was invalid twice: reply: Invalid JSON: trailing characters at line 2 column 1",
    'notes.0': 'language model request failed: gemini: stream error 503',
    notes: 'x', structure: 'y', expectations: 'z',
  }, REPORT.measured.topics);
  assert('each failed part is named in words, in the server order',
    parts.map((p) => p.part).join('|') === 'Assessment of "Friction"|Study notes for "First law"|Strengths and improvements|Topic structure|Expectations');
  assert('the server text is kept whole as the detail (for the debug log)', parts[0].detail.endsWith('trailing characters at line 2 column 1'));
  assert('the sentence is the agreed one, with no "re-run" advice',
    partFailed('Study notes for "First law"') === 'Study notes for "First law" couldn\'t be made right now. This is usually temporary.');
  assert('a topic index stage 1 never named still reads as a topic', partName('assessment.4', new Map()) === 'Assessment of "topic 5"');
  assert('an unknown key reads as part of the report, never the raw key', partName('something.new', new Map()) === 'Part of this report');
  assert('no errors: nothing to show', errorParts(undefined, null).length === 0 && errorParts({}, []).length === 0);
}

// --- which PDF ---
assert('?print=notes is the study notes', printKind('notes') === 'notes');
assert('?print=review and the old ?print=1 are the educator review', printKind('review') === 'review' && printKind('1') === 'review');
assert('two clearly labelled buttons',
  PRINTS.notes.button === 'Download study notes (PDF)' && PRINTS.review.button === 'Download educator review (PDF)');

// --- the sections of each PDF ---
const ids = (kind, report = REPORT) => printSections(view(report), kind);
assert('study notes: topics, study notes, interview questions, all there',
  ids('notes').map((s) => `${s.id}:${s.ok}`).join() === 'topics:true,study:true,questions:true');
assert('educator review: the eight educator sections, in order, all there',
  ids('review').map((s) => s.id).join() === 'expectations,timing,minutes,pauses,delivery,summary,feedback,evidence'
  && ids('review').every((s) => s.ok));
assert('no section is in both PDFs',
  PRINTS.notes.sections.every((s) => !PRINTS.review.sections.includes(s)));

// --- a failed stage: left out of the PDF, never an error ---
{
  const failedStage1 = {
    ...REPORT,
    measured: { ...REPORT.measured, topics: null },
    class_summary: null, educator_feedback: null, notes: null,
    errors: { structure: 'invalid twice' },
  };
  const notes = ids('notes', failedStage1);
  assert('stage 1 failed: topics, notes and questions are not available',
    notes.every((s) => !s.ok) && notes[0].title === 'Topics');
  const review = ids('review', failedStage1);
  assert('stage 1 failed: minutes, summary and feedback not available; measured parts stay',
    review.filter((s) => !s.ok).map((s) => s.id).join() === 'minutes,summary,feedback'
    && available(view(failedStage1), 'pauses') && available(view(failedStage1), 'timing'));
  const noBar = { ...REPORT, expectations: { text: null, source: 'ai_inferred', ai_generated: true } };
  assert('the expectations request failed: not available, not the fallback sentence',
    !available(view(noBar), 'expectations') && view(noBar).expectations.missing === true);
}

// --- an older report still prints ---
{
  const older = { ...REPORT, measured: { ...REPORT.measured }, notes: undefined };
  delete older.measured.delivery;
  const notes = ids('notes', older);
  assert('an older report (no study notes, no delivery): those parts are not available, the rest prints',
    notes.map((s) => `${s.id}:${s.ok}`).join() === 'topics:true,study:false,questions:false'
    && !available(view(older), 'delivery') && available(view(older), 'summary'));
  const noQuestions = {
    ...REPORT,
    notes: { ...REPORT.notes, detailed: REPORT.notes.detailed.map((t) => ({ ...t, questions: undefined })) },
  };
  assert('notes from before interview questions: the questions section is not available',
    !available(view(noQuestions), 'questions') && available(view(noQuestions), 'study'));
  assert('delivery measured as nothing (lines null): not available',
    !available(view({ ...REPORT, measured: { ...REPORT.measured, delivery: null } }), 'delivery'));
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
