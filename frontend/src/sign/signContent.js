/**
 * signContent.js -- every word and fixed colour of the Sign panel. The words
 * are docs/design/sign-on-air/README.md "Exact words"; the few marked
 * "not in the README" were chosen in this branch and are listed in the
 * learning document.
 */

export const SIGN = {
  headline: 'Sign',
  // Camera off: three numbered steps (an <ol>), then the button, then offNote.
  steps: [
    { n: '01', word: 'Teach', line: 'Show Vaani your signs, once.' },
    { n: '02', word: 'Sign', line: 'Hold each one for a second.' },
    { n: '03', word: 'Send', line: 'Vaani answers out loud and in words.' },
  ],
  offNote: 'Camera on only while this panel is open.',
  turnOn: 'Turn camera on',
  blocked: 'The camera is blocked. Allow it in the address bar, then try again.',
  tryAgain: 'Try again',
  noCamera: 'No camera found.',
  // Not in the README: the model download failed (offline, or blocked).
  modelFailed: 'The hand model did not load. Check the connection, then try again.',
  // Not in the README: shown while the camera or the model is starting.
  starting: 'Starting…',
  camera: 'Camera',
  cam: (hands) => (hands ? 'Cam 2 · 1 hand' : 'Cam 2 · no hand'),
  camPhone: 'Cam 2',
  capturing: 'Capturing',
  loadingModel: 'Cam 2 · loading the hand model', // not in the README
  switchLabel: 'Sign panel',
  sign: 'Sign',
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
