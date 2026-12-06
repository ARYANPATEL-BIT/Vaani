/**
 * signContent.js -- every word and fixed colour of the Sign panel. The words
 * are docs/design/sign-on-air/README.md "Exact words"; the few marked
 * "not in the README" were chosen in this branch and are listed in the
 * learning document.
 */

export const SIGN = {
  headline: 'Sign',
  // Camera off: three numbered steps (an <ol>), then the button, then offNote.
  // Not the README's: ISL mode is the default now (feat/isl-signs).
  steps: [
    { n: '01', word: 'Sign', line: 'Press Start, sign one word, press Stop.' },
    { n: '02', word: 'Check', line: 'Pick the right word if Vaani is unsure.' },
    { n: '03', word: 'Send', line: 'Vaani answers out loud and in words.' },
  ],
  offNote: 'Camera on only while this panel is open.',
  turnOn: 'Turn camera on',
  blocked: 'The camera is blocked. Allow it in the address bar, then try again.',
  tryAgain: 'Try again',
  noCamera: 'No camera found.',
  // Not in the README: the model download failed (offline, or blocked).
  modelFailed: 'The sign model did not start. Reload the page, then try again. The reason:',
  // Not in the README: shown while the camera or the model is starting.
  starting: 'Starting…',
  camera: 'Camera',
  cam: (hands) => (hands ? 'Cam 2 · 1 hand' : 'Cam 2 · no hand'),
  camPhone: 'Cam 2',
  camIsl: 'Cam 2 · body and hands', // not in the README (ISL mode)
  capturing: 'Capturing',
  loadingModel: 'Cam 2 · loading the hand model', // not in the README
  switchLabel: 'Sign panel',
  isl: 'ISL',
  sign: 'My signs',
  teach: (n) => `Teach · ${String(n).padStart(2, '0')}`,
  hold: (s, of) => `Hold ${s.toFixed(1)} / ${of.toFixed(1)} s`,
  confidence: (p) => `Confidence ${Math.round(p * 100)}%`,
  noMatch: 'No match',
  tooLow: 'Confidence too low',
  noSigns: 'No signs yet',
  teachFirst: 'Teach your first sign',
  caption: 'Caption',
  captionEmpty: 'Accepted signs line up here',
  clear: 'Clear',
  sendSentence: 'Send sentence ↵',
  word: 'Word',
  wordAria: 'Word to teach',
  capture: 'Capture',
  count: (n, of) => `${n} / ${of}`,
  forget: (w) => `Forget ${w}`,
  forgetAsk: 'Forget Please?',
  keep: 'Keep',
  forgetYes: 'Forget',
  wordsLabel: 'Taught signs',
  // Not in the README: saving to this browser's storage failed.
  saveFailed: "Could not save the sign: this browser's storage is full or blocked.",
  // ISL mode (feat/isl-signs; not in the README).
  islNote: 'Recognises single Indian Sign Language words from a fixed list, one sign at a time.',
  islStart: 'Start',
  islStop: 'Stop',
  islRecording: 'Signing',
  islHint: 'Press Start (or Space), sign one word, press Stop.',
  islReading: 'Reading the sign…',
  islRecordingLine: 'Press Stop (or Space) when the sign is done.',
  islTimer: (t, max) => `${t} / ${max}`,
  islChoose: 'Which one did you sign?',
  islNone: 'None of these',
  islAdded: (p) => (p === null ? 'Added' : `Added · ${Math.round(p * 100)}% sure`),
  islTooShort: 'That was too quick. Press Start, sign the whole word, then press Stop.',
  islLoadingModel: 'Loading the body and hand model…',
  islChecking: 'Looking for the sign service…',
  islOffline: 'The sign service is not running, so ISL words cannot be read right now.',
  islUseMine: 'Use My signs',
  islRetry: 'Try again',
  islSupported: (n) => `Supported signs · ${n}`,
  islSearch: 'Search supported signs',
  islNoResults: 'No supported sign matches.',
  tvAlt: 'Camera off',
  noSignal: 'NO SIGNAL',
  cameraOffCard: 'CAMERA OFF · NOTHING IS SEEN',
};

/** The camera box and the hand drawing are dark in both paper and ink. */
export const CAM_COLORS = {
  line: 'rgba(238, 233, 223, 0.85)', // cream bones
  joint: '#EEE9DF',                  // cream joints
  tip: '#FF3B1C',                    // red fingertips
};

/** The README's test card: seven vertical bars, left to right. */
export const TEST_CARD_BARS = ['#EEE9DF', '#CFC6B6', '#A39D92', '#FF3B1C', '#7D776E', '#3A332E', '#141312'];

/** Where the screen and the tally lamp sit in monitor.webp (1360 x 1040), in %. */
export const TV = {
  screen: { left: 16.47, top: 28.46, width: 48.24, height: 47.31 },
  lamp: { left: 79.85, top: 28.85, size: 3.1 },
  aspect: 1360 / 1040,
};
