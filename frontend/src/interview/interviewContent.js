/**
 * interviewContent.js -- the words of the /interview screens, in one place
 * (as lectureContent.js is for /observe). Labels for the server's values
 * (difficulty, question type, answer status, key point result) live here
 * too, so the pure view files and the components read the same words.
 * The server's own sentences (refusals, `reason`, `notice`, `error`) are
 * never rewritten: they are shown as they come.
 */

// The header's step dial (LectureHeader.jsx with these words).
export const STEPS = ['Pick', 'Settings', 'Interview', 'Report'];
export const HEADER = {
  file: 'File 005 — interview',
  title: 'Interview',
  steps: 'Interview steps',
  stepsLabel: 'Steps',
};

// Header lamp, the same { tone, text } shape as Observe's LAMP.
export const LAMP = {
  pick: { tone: 'off', text: 'Standby' },
  settings: { tone: 'off', text: 'Setting up' },
  planning: { tone: 'blink', text: 'Planning' },
  planned: { tone: 'on', text: 'Questions ready' },
  failed: { tone: 'off', text: 'Off air' },
  scoring: { tone: 'blink', text: 'Scoring' },
  scored: { tone: 'on', text: 'Report · ready' },
};

export const DIFFICULTIES = [
  { id: 'easy', label: 'Easy' },
  { id: 'medium', label: 'Medium' },
  { id: 'hard', label: 'Hard' },
  { id: 'mixed', label: 'Mixed' },
];
export const LANGUAGES = [
  { id: 'en', label: 'English' },
  { id: 'hi', label: 'Hindi' },
  { id: 'hinglish', label: 'Hinglish' },
];
export const INPUTS = [
  { id: 'voice', label: 'Voice' },
  { id: 'text', label: 'Text' },
];
/** What the settings start at (the server's own defaults, plus 10 questions). */
export const DEFAULT_SETTINGS = { questionCount: 10, difficulty: 'mixed', answerLanguage: 'en', input: 'voice' };

export const TYPE_LABEL = {
  conceptual: 'Conceptual',
  mechanism: 'Mechanism',
  'trade-off': 'Trade-off',
  scenario: 'Scenario',
  debugging: 'Debugging',
};
export const LEVEL_LABEL = { easy: 'Easy', medium: 'Medium', hard: 'Hard' };

export const STATUS_LABEL = {
  answered: 'Answered',
  skipped: 'Skipped',
  dont_know: 'Did not know',
  not_answered: 'Not answered: the interview ended first',
  not_asked: 'Not asked',
};
export const RESULT_LABEL = { covered: 'Covered', partly: 'Partly', missed: 'Missed' };
/** An interview's state on a history row; a scored one shows its score instead. */
export const STATE_LABEL = {
  planning: 'Planning',
  plan_failed: 'Not planned',
  planned: 'Planned',
  live: 'Live',
  scoring: 'Scoring',
  score_failed: 'Not scored',
};
export const END_LABEL = {
  student_ended: 'You ended it',
  server_restart: 'The server restarted',
  completed: 'Completed',
  disconnect: 'The connection dropped',
  asr_cap: 'The speech limit was reached',
};

export const TEXT = {
  pick: {
    title: 'Pick lectures',
    lede: 'Choose one or more of your analysed lectures. Vaani asks only about concepts that were actually taught.',
    cols: ['No.', 'Lecture', 'Date', 'To ask about'],
    empty: 'No lectures yet. Record or upload one in Observe first.',
    // Shown above the list only when it has lectures and none can be picked.
    noneSelectable: "None of these lectures can be used yet. Lectures analysed before interviews existed can't be used here. Record a new lecture in Observe and it will appear here, ready to pick.",
    toObserve: 'Go to Observe',
    next: 'Next: settings →',
    chosen: (n, max) => `${n} of ${max} picked`,
    foot: 'Only you can see your lectures and interviews',
  },
  settings: {
    title: 'Settings',
    back: '← Back to lectures',
    count: 'Number of questions',
    difficulty: 'Difficulty',
    language: 'You will answer in',
    languageNote: 'The interviewer speaks English. Your language is never marked down.',
    input: 'Answer by',
    create: 'Create interview',
    creating: 'Creating…',
  },
  planning: { title: 'Planning', line: 'Vaani is writing questions from what your lectures taught.', poll: (s) => `Checking every ${s} s` },
  planFailed: { title: 'Not planned', said: 'The server said', again: 'New interview' },
  planned: {
    title: 'Questions ready',
    fewer: 'Fewer questions than you asked for',
    count: (n) => `${n} ${n === 1 ? 'question' : 'questions'} planned`,
    preview: 'Live interviews are coming. For now you can see the questions and end to score.',
    listTitle: 'The questions (preview)',
    end: 'End and score',
    confirm: 'End it now? Unanswered questions score nothing.',
    keep: 'Keep',
  },
  scoring: { title: 'Scoring', line: 'Your answers are being scored against what the lecture taught.' },
  scoreFailed: { title: 'Not scored', again: 'Score again' },
  results: {
    scored: 'scored.',
    noScore: 'No score.',
    nothing: 'Nothing was answered.',
    overall: 'Overall',
    strongest: 'Strongest concepts',
    weakest: 'Weakest concepts',
    revise: 'Revise these next',
    perLecture: 'By lecture',
    questions: 'Questions and answers',
    yourAnswer: 'Your answer',
    followUp: 'Follow-up',
    outline: 'Model answer outline',
    taughtAt: 'See where it was taught',
    markdown: 'Download (Markdown)',
    pdf: 'Download (PDF)',
    none: 'None yet.',
  },
  back: '← Back',
  newInterview: '＋ New interview',
  loading: 'Loading…',
};
