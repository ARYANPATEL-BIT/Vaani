/**
 * interviewFixtures.js -- test data for the interview page's node tests,
 * built from the examples in docs/contracts.md section 7 (the interview in
 * 7.2, the report version 2 in 7.3) and filled out so every case appears
 * once: covered / partly / missed key points; a hint that capped the score
 * and one that did not; a high score made "partly correct" by a wrong
 * statement; a cross-lecture question; skipped; an answer the scorer could
 * not use; not answered; not asked.
 */

const L1 = { lecture_id: 'lec-newton', title: "Newton's laws" };
const L2 = { lecture_id: 'lec-friction', title: 'Friction' };

const src = (l, topic, concept) => ({ ...l, topic_idx: 0, topic, concept_idx: 0, concept });
const kp = (text, result, l, ids, quotes = []) => ({
  text, result, quotes, cites: [{ lecture_id: l.lecture_id, title: l.title, segment_ids: ids }],
});
const cite = (l, segmentId, startMs) => ({ lecture_id: l.lecture_id, title: l.title, segment_id: segmentId, start_ms: startMs });
const q = (index, fields) => ({
  index, type: 'conceptual', difficulty: 'easy', hint_used: false, repeats: 0, answer: null,
  capped_by_hint: false, counted: true, wrong: [], improve: [], ...fields,
});
const WRONG = {
  quote: 'static friction is always the same',
  why: 'Static friction grows with the push, up to a maximum.',
  correct: 'Static friction matches the push until it reaches its limit.',
  cites: [cite(L2, 42, 125000)],
};

export const MULTI_REPORT = {
  version: 2, interview_id: 'iv-1', mode: 'multi', input: 'text',
  settings: { question_count: 10, difficulty: 'mixed', answer_language: 'hinglish' },
  end_reason: 'student_ended',
  lectures: [L1, L2],
  summary: {
    overall_pct: 62.5, counted: 6, total: 8,
    answered: 5, skipped: 1, not_answered: 1, not_asked: 1, unscored: 1, hints_used: 2,
    per_lecture: [{ ...L1, questions: 4, score_pct: 70.0 }, { ...L2, questions: 3, score_pct: 50.0 }],
    strong: [{ concept: 'Inertia', lecture_id: L1.lecture_id, title: L1.title, topic: "Newton's first law", score_pct: 100.0 }],
    weak: [{ concept: 'Static friction', lecture_id: L2.lecture_id, title: L2.title, topic: 'Kinds of friction', score_pct: 25.0 }],
    missing: [{ concept: 'Static friction', lecture_id: L2.lecture_id, title: L2.title, topic: 'Kinds of friction', score_pct: 25.0,
      key_points: ['The normal force'] }],
    wrong: [{ question: 2, ...WRONG }],
    focus_next: [
      { concept: 'Static friction', lecture_id: L2.lecture_id, title: L2.title, topic: 'Kinds of friction', score_pct: 25.0,
        key_points: ['The normal force'], lines: [{ segment_id: 43, start_ms: 130000 }, { segment_id: 44, start_ms: 135500 }] },
      { concept: 'F = ma', lecture_id: L1.lecture_id, title: L1.title, topic: "Newton's second law", score_pct: 0.0,
        key_points: ['Force equals mass times acceleration'], lines: [] },
    ],
  },
  questions: [
    q(0, {
      text: 'A bus brakes suddenly. Why do standing passengers lurch forward?', type: 'scenario',
      sources: [src(L1, "Newton's first law", 'Inertia')], status: 'answered',
      answer: 'Their bodies keep moving because of inertia.', verdict: 'correct',
      key_points: [kp('A body keeps its state of motion unless a force acts', 'covered', L1, [12, 13], ['keep moving'])],
      improve: ['Clear and complete.'], score: 1, score_pct: 100.0,
    }),
    q(1, {
      text: 'Why does a block on a ramp start sliding only past some angle?', type: 'mechanism', difficulty: 'medium',
      sources: [src(L1, "Newton's second law", 'Net force'), src(L2, 'Kinds of friction', 'Static friction')],
      status: 'answered', answer: 'Gravity along the ramp beats the friction.', hint_used: true, verdict: 'correct',
      key_points: [kp('Gravity has a component along the slope', 'covered', L1, [20]), kp('Static friction has a maximum', 'covered', L2, [41])],
      score: 0.5, score_pct: 50.0, capped_by_hint: true,
    }),
    q(2, {
      text: 'What decides how large static friction can get?', difficulty: 'medium',
      sources: [src(L2, 'Kinds of friction', 'Static friction')], status: 'answered', hint_used: true,
      answer: 'How rough the surfaces are; static friction is always the same.', verdict: 'incorrect',
      key_points: [kp('The coefficient of static friction', 'partly', L2, [42], ['how rough']), kp('The normal force', 'missed', L2, [43])],
      wrong: [WRONG], improve: ['Name both factors: the surfaces and how hard they press together.'],
      score: 0.25, score_pct: 25.0,
    }),
    q(3, {
      text: 'State the second law in words.', sources: [src(L1, "Newton's second law", 'F = ma')], status: 'skipped',
      verdict: 'not answered', key_points: [kp('Force equals mass times acceleration', 'missed', L1, [22])], score: 0, score_pct: 0.0,
    }),
    q(4, {
      text: 'What is inertia?', sources: [src(L1, "Newton's first law", 'Inertia')], status: 'answered',
      answer: 'Resisting change of motion; heavier things have less of it.', verdict: 'partly correct',
      follow_up: 'What does that mean for a heavy box?', follow_up_answer: 'It is harder to start moving.',
      key_points: [kp('Resistance to a change in motion', 'covered', L1, [14], ['Resisting change of motion'])],
      wrong: [{ quote: 'heavier things have less of it', why: 'More mass means more inertia.', correct: 'A heavier object has more inertia.', cites: [] }],
      score: 1, score_pct: 100.0,
    }),
    q(5, {
      text: 'Give an example of the third law.', sources: [src(L1, "Newton's third law", 'Action and reaction')],
      status: 'answered', answer: 'Hmm.', counted: false, verdict: null, score: null, score_pct: null,
      key_points: [kp('Two bodies push on each other equally', null, L1, [30])],
    }),
    q(6, {
      text: 'Why do we wear shoes with grip?', sources: [src(L2, 'Uses of friction', 'Grip')],
      status: 'not_answered', verdict: 'not answered', counted: false, score: null, score_pct: null,
      key_points: [kp('More friction stops slipping', null, L2, [50])],
    }),
    q(7, {
      text: 'What is momentum?', sources: [src(L1, 'Momentum', 'Momentum')],
      status: 'not_asked', verdict: 'not answered', counted: false, score: null, score_pct: null,
      key_points: [kp('Mass times velocity', null, L1, [33])],
    }),
  ],
  scoring: { llm_calls: 1, corrections: { 'quote not found -> missed': 1 } },
  plan: { requested: 10, target: 10, kept: 8, notice: 'only 8 questions could be grounded', llm_calls: 1 },
};

/** The same, in single mode: one lecture, and nothing counted at all. */
export const EMPTY_SINGLE_REPORT = {
  ...MULTI_REPORT,
  mode: 'single',
  lectures: [L1],
  summary: {
    ...MULTI_REPORT.summary,
    overall_pct: null, counted: 0, total: 5, answered: 0, skipped: 0,
    not_answered: 0, not_asked: 5, unscored: 0, hints_used: 0,
    per_lecture: [{ ...L1, questions: 5, score_pct: null }], strong: [], weak: [], missing: [], wrong: [], focus_next: [],
  },
  questions: [MULTI_REPORT.questions[7]],
  scoring: { llm_calls: 0, corrections: {} },
  plan: { requested: 5, target: 5, kept: 5, notice: null, llm_calls: 1 },
};

/** GET /api/interviews/{id} for a planned multi interview (7.2's example). */
export const PLANNED_INTERVIEW = {
  id: 'iv-1', state: 'planned', mode: 'multi', input: 'text',
  settings: { question_count: 10, difficulty: 'mixed', answer_language: 'hinglish' },
  end_reason: null, error: null, notice: 'only 9 questions could be grounded', score_pct: null,
  created_at: '2026-12-08T10:00:00Z', started_at: null, ended_at: null, scored_at: null,
  lectures: [{ ...L1, quota: 5 }, { ...L2, quota: 4 }],
  questions: [
    { index: 0, type: 'scenario', difficulty: 'easy', text: 'A bus brakes suddenly. Why do standing passengers lurch forward?',
      sources: [{ lecture_id: L1.lecture_id, topic_idx: 0, topic: "Newton's first law", concept_idx: 1, concept: 'Inertia' }] },
    { index: 1, type: 'trade-off', difficulty: 'hard', text: 'When is more friction a bad thing?',
      sources: [{ lecture_id: L2.lecture_id, topic_idx: 1, topic: 'Uses of friction', concept_idx: 0, concept: 'Grip' }] },
  ],
};

/** GET /api/interviews/lectures: one of each kind of row. */
export const PICKABLE = [
  { id: 'a', title: "Newton's laws", subject: 'Physics', created_at: '2026-12-06T10:00:00Z', selectable: true, reason: null, taught_concepts: 7 },
  { id: 'b', title: 'Old lecture', subject: 'Physics', created_at: '2026-11-20T10:00:00Z', selectable: false, reason: 'needs re-analysis', taught_concepts: 0 },
  { id: 'c', title: 'Broken lecture', subject: 'Chemistry', created_at: '2026-11-18T10:00:00Z', selectable: false, reason: 'analysis failed', taught_concepts: 0 },
  { id: 'd', title: 'One idea', subject: 'Maths', created_at: '2026-11-10T10:00:00Z', selectable: true, reason: null, taught_concepts: 1 },
];
