/**
 * interviewFixtures.js -- test data for the interview page's node tests,
 * built from the examples in docs/contracts.md section 7 (the interview in
 * 7.2, the report in 7.3) and filled out so every case appears once:
 * covered / partly / missed key points, a hint that capped the score, a
 * hint that did not, a cross-lecture question, skipped, did not know, an
 * answer the scorer could not use, not answered and not asked.
 * Real interviews cannot have answers yet (the live session is not built),
 * so these are the only reports with answers the tests see.
 */

const L1 = { lecture_id: 'lec-newton', title: "Newton's laws" };
const L2 = { lecture_id: 'lec-friction', title: 'Friction' };

const src = (l, topic, concept) => ({ ...l, topic_idx: 0, topic, concept_idx: 0, concept });
const kp = (text, result, l, ids, quotes = []) => ({
  text, result, quotes, cites: [{ lecture_id: l.lecture_id, title: l.title, segment_ids: ids }],
});
const q = (index, fields) => ({
  index, type: 'conceptual', difficulty: 'easy', follow_up: null, hint_used: false, repeats: 0,
  answer: null, capped_by_hint: false, counted: true, ...fields,
});

export const MULTI_REPORT = {
  version: 1, interview_id: 'iv-1', mode: 'multi', input: 'text',
  settings: { question_count: 10, difficulty: 'mixed', answer_language: 'hinglish' },
  end_reason: 'student_ended',
  lectures: [L1, L2],
  summary: {
    overall_pct: 62.5, counted: 8, total: 10,
    answered: 6, skipped: 1, dont_know: 1, not_answered: 1, not_asked: 1, unscored: 0, hints_used: 2,
    per_lecture: [
      { ...L1, questions: 5, score_pct: 70.0 },
      { ...L2, questions: 4, score_pct: 50.0 },
    ],
    strongest: [{ concept: 'Inertia', title: L1.title, topic: "Newton's first law", score_pct: 100.0 }],
    weakest: [{ concept: 'Static friction', title: L2.title, topic: 'Kinds of friction', score_pct: 25.0 }],
    revise_next: [
      { concept: 'Static friction', lecture_id: L2.lecture_id, title: L2.title, topic: 'Kinds of friction', score_pct: 25.0, segment_ids: [41, 42] },
      { concept: 'Normal force', lecture_id: L2.lecture_id, title: L2.title, topic: 'Kinds of friction', score_pct: 0.0, segment_ids: [] },
    ],
  },
  questions: [
    q(0, {
      text: 'A bus brakes suddenly. Why do standing passengers lurch forward?', type: 'scenario',
      sources: [src(L1, "Newton's first law", 'Inertia')],
      status: 'answered', answer: 'Their bodies keep moving because of inertia.',
      key_points: [kp('A body keeps its state of motion unless a force acts', 'covered', L1, [12, 13], ['keep moving'])],
      score: 1, score_pct: 100.0,
    }),
    q(1, {
      text: 'Why does a block on a ramp start sliding only past some angle?', type: 'mechanism', difficulty: 'medium',
      sources: [src(L1, "Newton's second law", 'Net force'), src(L2, 'Kinds of friction', 'Static friction')],
      status: 'answered', answer: 'Gravity along the ramp beats the friction.', hint_used: true,
      follow_up: { question: 'Which friction is that?', answer: 'Static friction, until it slips.' },
      key_points: [
        kp('Gravity has a component along the slope', 'covered', L1, [20]),
        kp('Static friction has a maximum', 'covered', L2, [41]),
      ],
      score: 0.5, score_pct: 50.0, capped_by_hint: true,
    }),
    q(2, {
      text: 'What decides how large static friction can get?', difficulty: 'medium',
      sources: [src(L2, 'Kinds of friction', 'Static friction')],
      status: 'answered', answer: 'How rough the surfaces are.', hint_used: true,
      key_points: [
        kp('The coefficient of static friction', 'partly', L2, [42], ['how rough']),
        kp('The normal force', 'missed', L2, [43]),
      ],
      score: 0.25, score_pct: 25.0,
    }),
    q(3, {
      text: 'State the second law in words.', sources: [src(L1, "Newton's second law", 'F = ma')],
      status: 'skipped', key_points: [kp('Force equals mass times acceleration', 'missed', L1, [22])], score: 0, score_pct: 0.0,
    }),
    q(4, {
      text: 'What is the normal force?', sources: [src(L2, 'Kinds of friction', 'Normal force')],
      status: 'dont_know', answer: 'I do not know.', key_points: [kp('The push of a surface, perpendicular to it', 'missed', L2, [44])],
      score: 0, score_pct: 0.0,
    }),
    q(5, {
      text: 'Give an example of the third law.', sources: [src(L1, "Newton's third law", 'Action and reaction')],
      status: 'answered', answer: 'Hmm.', counted: false, score: null, score_pct: null,
      key_points: [kp('Two bodies push on each other equally', null, L1, [30])],
    }),
    q(6, {
      text: 'Why do we wear shoes with grip?', sources: [src(L2, 'Uses of friction', 'Grip')],
      status: 'not_answered', counted: false, score: null, score_pct: null,
      key_points: [kp('More friction stops slipping', null, L2, [50])],
    }),
    q(7, {
      text: 'What is momentum?', sources: [src(L1, 'Momentum', 'Momentum')],
      status: 'not_asked', counted: false, score: null, score_pct: null,
      key_points: [kp('Mass times velocity', null, L1, [33])],
    }),
  ],
  scoring: { llm_calls: 1, corrections: { 'quote not found -> missed': 1 } },
  plan: { requested: 10, target: 10, kept: 9, notice: 'only 9 questions could be grounded', llm_calls: 1 },
};

/** The same, in single mode: one lecture, and nothing counted at all. */
export const EMPTY_SINGLE_REPORT = {
  ...MULTI_REPORT,
  mode: 'single',
  lectures: [L1],
  summary: {
    ...MULTI_REPORT.summary,
    overall_pct: null, counted: 0, total: 5, answered: 0, skipped: 0, dont_know: 0,
    not_answered: 0, not_asked: 5, unscored: 0, hints_used: 0,
    per_lecture: [{ ...L1, questions: 5, score_pct: null }], strongest: [], weakest: [], revise_next: [],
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
