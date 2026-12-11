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
  picked: { tone: 'on', text: 'Cards ready' }, // the pick step with something picked
  settings: { tone: 'off', text: 'Setting up' },
  planning: { tone: 'blink', text: 'Planning' },
  planned: { tone: 'on', text: 'Questions ready' },
  live: { tone: 'on', text: 'On air' },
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
  { id: 'voice', label: 'Voice (click to talk)' },
  { id: 'text', label: 'Typing' },
];
// Follow-up questions: on or off (the server's default is on).
export const FOLLOW_UPS = [
  { id: true, label: 'On' },
  { id: false, label: 'Off' },
];
/** What the settings start at (the server's own defaults, plus 10 questions). */
export const DEFAULT_SETTINGS = { questionCount: 10, difficulty: 'mixed', answerLanguage: 'en', input: 'voice', followUps: true };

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
/** A question's verdict (report v2), computed by the server; null: not scored. */
export const VERDICT_LABEL = {
  correct: 'Correct',
  'partly correct': 'Partly correct',
  incorrect: 'Incorrect',
  'not answered': 'Not answered',
};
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

// A socket error during the interview, by its code: a plain note, never
// the server's text (that goes to console.debug, useInterviewSession.js).
export const SESSION_NOTES = {
  ASR_FAILED: "Your answer couldn't be heard. Click to talk and say it again.",
  INPUT_REJECTED: "That part of your answer wasn't kept. Say it again in other words.",
  TTS_FAILED: "The question couldn't be read aloud. Read it on screen, or press Replay.",
  BAD_MESSAGE: "That was sent too soon. Wait a moment, then send it again.",
  other: "That didn't work. Try again, or end the interview: your answers so far are kept.",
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
  // The clipboard beside the list (ClipPanel.jsx, ClipBoard.jsx).
  clip: {
    label: (n, m) => `Running order · ${n} of ${m} picked`,
    heading: (n) => `${n} ${n === 1 ? 'lecture' : 'lectures'} clipped.`,
    concepts: (n) => `${n} ${n === 1 ? 'concept' : 'concepts'}`,
    toAsk: (n) => `${n} ${n === 1 ? 'concept' : 'concepts'} to ask about`,
    coverage: (c, s) => `${c} ${c === 1 ? 'concept' : 'concepts'} · ${s} ${s === 1 ? 'subject' : 'subjects'}`,
    list: 'Picked lectures, newest first',
    remove: (title) => `Remove ${title}`,
    added: (title) => `${title} added`,
    removed: (title) => `${title} removed`,
    picked: (n) => `${n} picked`,
    open: 'Show the clipboard',
  },
  settings: {
    title: 'Settings',
    back: '← Back to lectures',
    count: 'Number of questions',
    difficulty: 'Difficulty',
    language: 'You will answer in',
    languageNote: 'The interviewer speaks English. Your language is never marked down.',
    input: 'Answer by',
    followUps: 'Follow-up questions',
    followUpsNote: 'When an answer is only partly there, the interviewer may ask one short follow-up. It never lowers your score.',
    create: 'Create interview',
    creating: 'Creating…',
  },
  planning: { title: 'Planning', line: 'Vaani is writing questions from what your lectures taught.', poll: (s) => `Checking every ${s} s` },
  // The server's error text is never shown (console.debug only, StatusScreen.jsx).
  planFailed: {
    title: 'Not planned',
    said: 'What happened',
    message: "The questions couldn't be written right now. This is usually temporary: start a new interview.",
    again: 'New interview',
  },
  planned: {
    title: 'Questions ready',
    fewer: 'Fewer questions than you asked for',
    count: (n) => `${n} ${n === 1 ? 'question' : 'questions'} planned`,
    howVoice: 'One question at a time, spoken aloud. Click the talk button (or press the space bar) to start, and again to send; you can talk several times. Press Next when you are done.',
    howText: 'One question at a time, spoken aloud. Type your answer in one or more pieces, then press Next.',
    start: 'Start the interview',
    end: 'End and score',
    confirm: 'End it now? Unanswered questions score nothing.',
    keep: 'Keep',
  },
  live: {
    title: 'In progress',
    line: 'This interview is running in another tab, or its connection closed and it is being ended. This page updates by itself.',
  },
  session: {
    connecting: 'Connecting…',
    speaking: 'The interviewer is speaking',
    ready: 'Your turn',
    recording: 'Recording… click to send',
    transcribing: 'Sending your words…',
    waiting: 'One moment…',
    judging: 'Thinking…',
    ended: 'That was the interview. Scoring your answers…',
    clickToTalk: 'Click to talk',
    talkKey: 'or press the space bar',
    recordingNow: 'Recording',
    clickToSend: 'Click again (or press space) to send',
    sending: 'Sending…',
    typeLabel: 'Your answer (you can send it in pieces)',
    add: 'Add to answer',
    soFar: 'Your answer so far',
    followUp: 'Follow-up',
    firstAnswer: 'Your first answer',
    nothingYet: 'Nothing yet.',
    hint: 'Hint',
    hintWarn: 'A hint lowers this question\'s score',
    hintGiven: 'Hint',
    replay: 'Replay the question',
    replayFollowUp: 'Replay the follow-up',
    redo: 'Redo',
    skip: 'Skip',
    end: 'End interview',
    endConfirm: 'End now? Questions not answered score nothing.',
    keep: 'Keep going',
    dropped: 'The connection to the interview was lost. What you answered so far is saved and is being scored.',
    seeResults: 'See your results',
  },
  scoring: { title: 'Scoring', line: 'Your answers are being scored against what the lecture taught.' },
  scoreFailed: {
    title: 'Not scored',
    message: "Your answers couldn't be scored right now. This is usually temporary: press Score again.",
    again: 'Score again',
  },
  unknownState: "This interview can't be shown on this page. Reload it, or go back to your interviews.",
  results: {
    scored: 'scored.',
    noScore: 'No score.',
    nothing: 'Nothing was answered.',
    overall: 'Overall',
    strong: 'Strong topics',
    weak: 'Weak topics',
    focusNext: 'Focus next',
    missing: 'What was missing',
    wrong: 'What was wrong',
    correct: 'Correct version',
    perLecture: 'By lecture',
    questions: 'Questions and answers',
    yourAnswer: 'Your answer',
    followUp: 'Follow-up',
    yourFollowUpAnswer: 'Your answer to the follow-up',
    followUpUnanswered: 'Not answered.',
    improve: 'How to improve',
    outline: 'Answer outline',
    keyPoints: 'Key points',
    taughtAt: 'See where it was taught',
    markdown: 'Download (Markdown)',
    pdf: 'Download (PDF)',
    none: 'None yet.',
  },
  back: '← Back',
  newInterview: '＋ New interview',
  loading: 'Loading…',
};
