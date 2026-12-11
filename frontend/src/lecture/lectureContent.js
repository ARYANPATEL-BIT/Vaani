/**
 * lectureContent.js -- the words of the /observe "On Air" screens (lecture
 * mode, called "Observe" on screen; one recorded class is "an observation")
 * (docs/design/lecture-on-air/). Components read them from here, like
 * talkContent.js for /talk. Report words follow LECTURE API v0.4 (report
 * v3) and live in reportView.js (CONCEPT_LABEL, VERDICT_LABEL, OUTCOME_LABEL).
 */

export const STEPS = ['Plan', 'Tape', 'Processing', 'Report'];

// Header lamp: tone "off" = an empty ring, "on" = a red dot, "blink" = a
// blinking red dot.
export const LAMP = {
  list: { tone: 'off', text: 'Off air · listening only' },
  offAir: { tone: 'off', text: 'Off air' },
  rec: { tone: 'blink', text: 'Rec' },
  sending: { tone: 'blink', text: 'Sending tape' },
  processing: { tone: 'blink', text: 'Processing' },
  ready: { tone: 'on', text: 'Report · ready' },
};

export const TEXT = {
  file: 'File 003 — observe',
  title: 'Observe',
  steps: 'Observe steps',
  stepsLabel: 'Steps',
  list: {
    title: 'Observe',
    newButton: '＋ New observation',
    lede: 'Record or upload a class. Vaani only listens here — it never speaks — and reports against your plan.',
    archive: 'Tape archive',
    cols: ['No.', 'Tape', 'Title', 'Scheduled', 'Status'],
    empty: 'No tapes yet. Make a new observation to start.',
    open: 'Open →',
    del: 'Delete',
    confirm: 'Delete it? Transcript and report go too.',
    keep: 'Keep',
    footLeft: (n) => `${String(n).padStart(2, '0')} tapes · newest first · only you can see your observations`,
    footRight: (s) => `Processing tapes check in every ${s} s`,
  },
  chip: {
    recording: 'Waiting for audio',
    processing: 'Processing',
    ready: 'Ready',
    failed: 'Failed',
  },
  form: {
    title: 'The plan',
    lede: 'The report is scored against this. Write topics the way you would say them in class.',
    fields: {
      title: 'Title',
      subject: 'Subject',
      audience: 'Audience (class or group)',
      expectations: 'Expectations (optional)',
      start: 'Scheduled start',
      end: 'Scheduled end',
    },
    expectationsExample: 'Leave empty and Vaani will infer them from the subject, topics and audience',
    // The language the AI writes the report's text in; measured labels stay English.
    reportLanguage: 'Report language',
    reportLanguages: [{ id: 'en', label: 'English' }, { id: 'hi', label: 'Hindi (हिन्दी)' }],
    reportLanguageNote: 'Tips, study notes and feedback are written in this language.',
    order: 'Topics to cover',
    topics: (n) => `${String(n).padStart(2, '0')} topics`,
    topicName: (i) => `Topic ${i} name`,
    topicExample: 'Name each topic the way you would say it in class. Today\'s scope is optional: use it when only part of a topic is meant for this session.',
    topicScope: (i) => `Topic ${i}: today's scope (optional)`,
    scopeExample: 'Today\'s scope (optional), e.g. only the introduction today',
    remove: (i) => `Remove topic ${i}`,
    add: '＋ Add topic',
    full: (n) => `${n} topics is the most one observation can have.`,
    label: 'Tape label',
    untitled: 'Untitled tape',
    labelHint: 'The label writes itself as you type the title.',
    cancel: 'Cancel',
    create: 'Create observation →',
    creating: 'Creating…',
  },
  source: { group: 'Audio source', record: '● Record here', upload: '↥ Upload a file' },
  aside: {
    order: 'Topics to cover',
    record: 'Topics are matched after the class, from the transcript. Nothing is judged while you teach.',
    upload: 'A recording can be sent once per observation. To try again with another file, make a new observation.',
    processing: 'Two phases: every chunk is transcribed (or marked failed), then one analysis pass builds the report.',
    failed: 'The plan is kept until you delete the observation.',
  },
  rec: {
    for: 'Recording for',
    ready: 'Ready to record',
    sent: (a, b) => `Chunks sent ${a} / ${b}`,
    waiting: (n) => `${n} waiting`,
    retryIn: (s) => `trying again in ${s} s`,
    refused: (n) => `${n} refused by the server`,
    liveTape: (s) => `Live tape · one complete file every ${s} s`,
    legend: ['■ sent', '■ waiting', '▥ recording now'],
    counter: 'Tape counter',
    start: '● Start recording',
    end: '■ End observation',
    ending: 'Sending the last chunks…',
    retry: 'Try again',
    keepOpen: 'Keep this tab open. Closing it loses chunks still waiting — you will be warned.',
    keepOpenPhone: 'Keep the screen on and this tab open.',
    // Shown while recording when the browser cannot hold a screen wake lock (wakeLock.js).
    keepScreenOn: 'Keep this screen on',
  },
  upload: {
    title: 'Drop a tape',
    drop: 'Drop the recording here, or',
    choose: 'choose a file',
    file: 'Recording file',
    progress: 'Upload progress',
    send: 'Send this tape →',
    sent: (pct, a, b) => `${pct}% · ${a} of ${b} MB sent`,
    received: 'Received. Starting…',
    then: 'Then it starts on its own',
    startedAt: 'Recording started at (optional)',
    startedHint: 'A file knows how long it is, not when it began. Give the start time and the report can say "On time" or "Late by N min".',
    how: 'One request, the whole file. The server cuts it into short pieces and transcribes them one at a time.',
  },
  processing: {
    title: 'Processing',
    line: (done, total, failed) => `Transcribing · ${done} of ${total} chunks done · ${failed} failed`,
    hint: (s) => `Then the plan is matched. This page checks again every ${s} s — you can leave and come back.`,
    soFar: 'Transcript so far',
    grows: 'It grows as chunks finish',
  },
  // "Which topics did you complete?" (CompletionChecklist.jsx, LECTURE API v0.9).
  completion: {
    question: 'Which topics did you complete?',
    hint: 'Ticked: the notes add what an interviewer expects on the whole topic. Unticked: it continues next class, and the questions stay on what was taught.',
    save: 'Save and analyse →',
    skip: 'Skip',
    countdown: (left) => `The analysis starts on its own in ${left}, with every topic continuing next class.`,
  },
  failed: {
    title: 'Failed',
    said: 'What happened',
    // The server's own error text is never shown (console.debug only).
    message: "This recording couldn't be turned into a report.",
    explain: "A failed observation can't be restarted. Delete it, or make a new observation and send the recording again.",
    back: '← Back to Observe',
    del: 'Delete this observation',
    newOne: '＋ New observation',
  },
  report: {
    noSpeech: 'No speech was transcribed.',
    transcript: 'Transcript',
    lines: (n) => `${n} lines`,
    quotes: 'Quotes in the report are copied from here, never written by the model.',
    hideTranscript: 'Hide transcript',
    showTranscript: 'Show transcript',
    expectations: 'Expectations',
    inferred: 'AI-inferred',
    showAll: (n) => (n ? `Show all ${n} ↓` : 'Show all ↓'),
    showLess: 'Show less ↑',
  },
  back: '← Back to Observe',
  loading: 'Loading the tape…',
};
