/**
 * landingContent.js -- every word, colour, link, timing and image on the
 * landing page ("On Air" design, docs/design/landing-on-air/).
 *
 * The section components only lay this out. To change the copy, a colour,
 * the demo script or the measured latency, change it here and nowhere else.
 *
 * Images use `new URL('./assets/x.webp', import.meta.url).href` instead of
 * `import x from ...`: Vite still swaps in the fingerprinted file at build
 * time, but plain Node (demoScript.test.js imports this file) just sees a
 * string and does not try to load an image as JavaScript.
 */

const img = (name) => new URL(`./assets/${name}`, import.meta.url).href;

// The voice app. Every "Open the app" / "Start talking" link goes here.
// Observe and the interview have their own routes (OBSERVE_PATH and
// INTERVIEW_PATH in ../config.js, the same constants router.jsx uses).
export const APP_PATH = '/talk';

// The palette. LandingPage.jsx turns each entry into a CSS variable
// (--lp-paper, --lp-ink, ...) and the stylesheets only use the variables.
export const PALETTE = {
  paper: '#EEE9DF',
  paperDeep: '#E4DDD0',  // the voices section
  ink: '#141312',
  tape: '#1A1816',       // the tape and the monitor
  tapeLine: '#34302B',
  tapeTrack: '#24211E',
  red: '#FF3B1C',        // fills, lines, and red text on ink (about 5.2:1)
  // #FF3B1C on paper is only about 2.9:1, too low for text. Red text on
  // paper uses this deeper red instead (about 5.3:1 on paper, 4.7:1 on
  // paperDeep). See docs/learning/frontend-learning/21-landing-on-air.md.
  redText: '#B8240A',
  muted: '#5E5950',      // secondary text on paper
  mutedInk: '#A39D92',   // secondary text on ink
  softInk: '#C9C3B8',    // nav links on ink
  faint: '#8A847A',      // inactive big step numbers on paper (3:1, large text)
  rule: '#CFC6B6',
  dim: '#4A453F',
  footerMark: '#2A2724',
  dial: '#EEE3D0',       // the radio's dial panel (ink and redText sit on it)
  pulse: 'rgba(255, 59, 28, 0.55)', // the grille's pulse ring (red, see-through)
  // The always-dark pieces (ink bands, tape, monitor, nav, loader, dial)
  // reset --lp-paper / --lp-ink to these two (landing.css). On paper they
  // are just paper and ink, so the reset changes nothing.
  bandPaper: '#EEE9DF',
  bandInk: '#141312',
  // The cut band's words and wave sit ON the portrait, whose background is
  // light paper in both modes, so they keep paper-mode colours in ink mode.
  bandMuted: '#5E5950',
  bandRedText: '#B8240A',
};

/** The header's Paper / Ink switch: its label names what a click does. */
export const THEME_TOGGLE = { ink: 'Ink mode', paper: 'Paper mode', iconPx: 18 };

export const IMAGES = {
  portrait: img('portrait.webp'),
  reel: img('reel.webp'),
  chai: img('chai.webp'),
  notebook: img('notebook.webp'),
  spanner: img('spanner.webp'),
  radio: img('radio.webp'),
  cursor: img('cursor.png'),
};
// The scissors cursor's hotspot: the pixel (from the top-left of
// cursor.png) that is the actual click point.
export const CURSOR_HOTSPOT = { x: 5, y: 2 };

export const BRAND = {
  hindi: 'वाणी', // the word Vaani in Devanagari
  hindiWord: 'हिन्दी', // "Hindi" in Devanagari
};

// Section links in the floating nav and the footer (in-page anchors).
export const NAV_LINKS = [
  { href: '#idea', label: 'Idea' },
  { href: '#cut', label: 'Cut in' },
  { href: '#voices', label: 'Voices' },
  { href: '#observe', label: 'Observe' },
  { href: '#interview', label: 'Interview' },
];

export const CLOCK = { timeZone: 'Asia/Kolkata', label: 'IST', everyMs: 15000 };

export const PRELOADER = {
  label: 'Tuning in',
  countS: 1.8,      // the counter reaches 100 after this long
  liftStartS: 1.9,  // the panel starts to lift away
  liftS: 0.9,       // and is gone this long after
  leadS: 2.2,       // the headline letters start rising after this
  sessionKey: 'vaani-landing-preloader',
};

export const HERO = {
  onAir: 'On air',
  openApp: 'Open the app',
  signIn: 'Sign in',        // shown unless signed in or auth is off; no Sign up: access is by allowlist
  signedInAs: 'Signed in as', // read by screen readers before the first name
  logOut: 'Log out',          // shown next to the name when signed in
  backToTop: 'Vaani, back to top',
  fileLabel: 'File 001 — a real-time voice agent',
  languages: 'Hindi · English · Hinglish',
  headline: ['TALK', 'OVER', 'IT.'],
  headlineSpoken: 'Talk over it.',
  redChars: '.',          // characters drawn in red
  letterStepS: 0.045,     // each letter rises this long after the previous one
  description:
    'Talk to it, record your classes with it, and get interviewed on what you learned. In Hindi, English or both.',
  cta: 'Start talking',
};

// The small index under the hero: one link per part of the page. `sections`
// is the eyebrow numbers each part covers, so the index and the section
// eyebrows (IDEA, STORY, VOICES, OBSERVE, INTERVIEW) must agree.
export const INDEX = {
  label: 'On this page',
  items: [
    { href: '#idea', name: 'Talk', sections: '01 – 03' },
    { href: '#observe', name: 'Observe', sections: '04' },
    { href: '#interview', name: 'Interview', sections: '05' },
  ],
};

// The scripted demo on the tape. All times in seconds. Times after the cut
// are measured from the cut, so moving the cut moves everything after it.
export const DEMO = {
  title: 'Live tape',
  badge: 'Scripted demo · no microphone',
  tracks: ['01 Vaani', '02 You'],
  speakers: { vaani: 'Vaani', user: 'You' },
  lines: {
    vaani: 'Sure. First rinse one cup of lentils, then heat the',
    user: 'Wait, I don’t have a pressure cooker.',
    reply: 'No problem. A covered pot works too. It just takes a little longer.',
  },
  timeline: {
    vaaniStart: 0.5, vaaniTyping: 4.3, // the first answer types out
    defaultCut: 4.8,   // where the cut falls if nobody presses Cut in
    earliestCut: 0.8,  // Cut in is enabled from here until the cut
    userDelay: 0.4, userTyping: 1.9,   // the user's line, after the cut
    thinkDelay: 2.3,   // from cut + this: thinking
    replyDelay: 3.1, replyTyping: 3.2, // the new answer, after the cut
    idleDelay: 6.3,    // from cut + this: "your turn"
    loopTail: 8.6,     // the loop restarts at cut + this
    flashS: 0.45,      // the red flash on the cut fades over this long
  },
  stillFrameAt: 11.15, // reduced motion shows this moment (default cut)
  labels: {
    idle: 'your turn',
    speak: 'Vaani is speaking',
    cut: 'cut — vaani stopped',
    you: 'listening to you',
    think: 'thinking',
    reply: 'answering what you said',
  },
  hints: {
    reduced: 'Motion is reduced. This is the finished exchange.',
    cutDone: 'You cut it off mid-word. Now try it with your voice.',
    canCut: 'Press while Vaani is speaking.',
    waiting: 'It stops the moment you speak.',
  },
  cutButton: 'Cut in',
  cutLabel: 'Cut in: interrupt Vaani',
  pause: 'Pause',
  play: 'Play',
};

// The tape canvas (drawTape.js).
export const TAPE = {
  heightPx: 250,
  playheadAt: 0.64,                 // the playhead sits at 64% of the width
  speedPxPerS: { min: 48, max: 110, perWidth: 1 / 9 }, // scroll speed
  barGapPx: 5, barWidthPx: 3,       // one bar every 5 px of tape
  maxDpr: 2,                        // never more than 2 canvas px per CSS px
  maxCanvasPx: 3400,                // ... nor this many pixels across
  maxStepS: 0.05,                   // a long gap between frames counts as this
  fadePx: 70,                       // old tape fades out on the left
  colours: {
    future: 'rgba(0,0,0,0.22)', divider: '#34302B', baseline: '#2C2925',
    ticks: '#A39D92', vaani: '238,233,223', playhead: '#EEE9DF',
    cutText: '#141312', fade: '26,24,22',
  },
};

// She interrupts; the cut lands on Vaani's wave, never on her. The picture
// stays whole and still: only the wave strip beside her hand moves.
export const CUT_BAND = {
  eyebrow: 'You cut in',
  title: ['Say ', '“wait”', '.'], // the middle part is red
  text: 'She says wait. Vaani stops mid-word.',
  alt: 'Illustration of a young woman in a red kurta, mid-word, raising her hand as if to say wait.',
  tag: 'Cut 00:04.80',
  wave: {
    label: 'Vaani',
    bars: 48,
    seed: 2.1,   // fixes the bar heights, so the wave looks the same every visit
    cutAt: 0.75, // the cut falls after 75% of the bars; the rest go flat
  },
  // The strip's box in % of the picture's box: the empty paper left of her
  // hand (portrait.webp is 1600 x 1067; her hand starts at about 42% across).
  strip: { left: 3, top: 68, width: 34 },
};

// One copy of the ticker holds the phrases `repeat` times, so one copy is
// wider than a 2560 px screen and the loop never shows a gap at its end.
// The loop takes secondsPerRepeat per repeat, which keeps the old speed.
export const TICKER = {
  phrases: ['Interrupt any time', '<hindi>', 'English', 'Hinglish', 'Three voices', 'Lecture notes', 'Mock interviews'],
  repeat: 3,
  secondsPerRepeat: 29,
};

export const IDEA = {
  eyebrow: '01 — The idea',
  text: 'Talk to it the way you talk to a person. Change your mind halfway, cut in mid-sentence, and Vaani stops, listens, and answers what you just said.',
  redWords: ['stops,', 'listens,'],
  // Word i lights up over [start + i/n * span, + width] % of the section's
  // pass through the screen ("cover" range of its view timeline).
  range: { start: 18, span: 38, width: 7 },
};

export const STORY = {
  title: 'When you cut in',
  eyebrow: '02 — Three things, in a fixed order',
  monitor: 'Monitor',
  steps: [
    { name: 'It hears you', text: 'The moment you start talking, Vaani notices. It does not wait for its own sentence to end.', tag: 'You spoke', note: 'Your voice shows up on your lane. Vaani notices right away.' },
    { name: 'It goes quiet', text: 'Vaani stops talking right there, mid-word. The rest of what it was saying is never heard.', tag: 'Stopped', note: 'Everything after the red line is dropped. You hear it stop here.' },
    { name: 'It drops the old reply', text: 'The answer it was getting ready is thrown away. Then it answers what you just said.', tag: 'Thrown away', note: 'The half-made reply is gone, so nothing old comes back later.' },
  ],
  // Monitor lanes: a solid block (a) and a dashed "dropped" block (b), in %
  // of the lane. `step` is the story step that lights the lane up.
  lanes: [
    { name: 'You', step: 0, a: [50, 50], b: null, tag: 'Speaking' },
    { name: 'Vaani', step: 1, a: [0, 50], b: [50, 46], tag: 'Stopped' },
    { name: 'Next reply', step: 2, a: [0, 52], b: [52, 44], tag: 'Thrown away' },
  ],
  // The step whose box crosses the middle 10% of the screen is active.
  observerMargin: '-45% 0px -45% 0px',
};

// The three personas in backend/config.toml [personas].
export const VOICES = {
  eyebrow: '03 — Three voices, one speaker each in English and ',
  languages: 'English · ',
  talkTo: 'Talk to',
  rotateMs: 4500, // auto-advance until the visitor picks one
  bars: 36,       // waveform bars on the card
  list: [
    { name: 'Default', img: IMAGES.chai, motion: 'float', seed: 1.3, mood: 'Friendly, for everyday questions.', text: 'A general voice assistant. Ask about anything, change the subject, or cut it off and ask again.' },
    { name: 'Tutor', img: IMAGES.notebook, motion: 'tilt', seed: 2.9, mood: 'Patient, and checks you followed.', text: 'Explains step by step and asks whether it made sense before moving on. Interrupt with a question any time.' },
    { name: 'Support', img: IMAGES.spanner, motion: 'twist', seed: 4.7, mood: 'Short, practical answers.', text: 'Gets to the point and keeps replies brief, for when you want the fix and not the lecture.' },
  ],
};

// The two feature sections after the voices (FeatureSection.jsx). Every
// line on the cards is made-up sample text: no real class, no real student.
// `delayS` is when each piece appears after the card scrolls into view.
export const OBSERVE = {
  id: 'observe',
  eyebrow: '04 — Observe',
  title: 'Record a class. Get the notes.',
  text: 'Record a lecture in Hindi, English or both. Vaani checks what you covered, writes study notes for students, points out long pauses, and gives you a review of how the class went. Download both as PDFs.',
  chips: ['What was covered', 'Study notes', 'Long pauses', 'Two PDFs'],
  button: 'Open Observe',
  card: {
    label: 'Observe', tag: 'Class 7 · Photosynthesis',
    tape: 'Tape', length: '42:10', // the recording strip's label and length
    pauseAt: [44, 4], // the long pause on the strip: [left %, width %]
    fillS: 1.4,       // the strip fills over this long
    report: 'Report', pdfTag: 'PDF',
    lines: [
      { text: 'Light and chlorophyll · covered', delayS: 1.6 },
      { text: 'Making glucose · covered', delayS: 1.9 },
      { text: 'Long pause at 18:40 · 26 s', delayS: 2.2, flag: true },
      { text: 'Review of the class · ready', delayS: 2.5 },
    ],
    pdfs: [{ name: 'Study notes', delayS: 3.0 }, { name: 'Educator review', delayS: 3.25 }],
  },
};

export const INTERVIEW = {
  id: 'interview',
  eyebrow: '05 — Interview',
  title: 'Then get asked about it.',
  // Every claim is built: follow-ups (backend/vaani/interviews/follow_up.py,
  // at most one per question, on by default) and hints (asking for one caps
  // that question's score).
  text: 'Vaani builds a mock interview from what was actually taught. Answer by voice or by typing, one question at a time. Leave something out and it asks a follow-up. Stuck? Ask for a hint. At the end you get a score, corrections for anything you got wrong, and the topics to revise.',
  chips: ['Voice or typed', 'Follow-ups', 'Hints', 'Corrections', 'What to revise'],
  button: 'Start an interview',
  card: {
    label: 'Interview', tag: 'Mock interview', asker: 'Vaani', you: 'You',
    question: { text: 'What does a plant take in to make its food?', delayS: 0.3 },
    // Typed out letter by letter: keep it short, it is one line on a phone.
    answer: { text: 'Sunlight, water and oxygen.', delayS: 1.0, typeS: 1.4 },
    // The answer is only partly there, so Vaani asks one follow-up.
    followUp: { label: 'Follow-up', text: 'And what does it take in from the air?', delayS: 2.8 },
    score: { pct: 72, label: 'Score', delayS: 3.4, fillS: 1.0 },
    correction: { label: 'Correction', text: 'It takes in carbon dioxide, not oxygen.', delayS: 4.4 },
  },
};

// The radio is the closing link. Every overlay position is a percentage of
// the radio image's box (radio.webp, 640 x 431), measured on the dial window
// and the speaker grille, so the overlays stay on them at any width.
export const CLOSING = {
  text: 'Say something. Then change your mind halfway.',
  ariaLabel: 'Start talking: open the Vaani app',
  label: ['Start', 'talking ↗'], // two lines on the dial
  smallLink: 'or open the app →',
  dial: { left: 52.1, top: 38.9, width: 28.9, height: 18.5 },
  grille: { left: 16.1, top: 32.7, width: 33.8 },
  // The radio itself inside the image's transparent margins (measured from
  // the alpha channel). The box is sized so this part fills the column, and
  // the focus ring is drawn around it, not around the margins.
  visible: { left: 11.6, top: 3.7, width: 76.4, height: 92.3 },
  imagePx: { width: 640, height: 431 }, // radio.webp; the box keeps this shape
  maxBoxPx: 760, // desktop cap: the visible radio is then about 580 px wide
  // The label font follows the radio box: phone size at a 450 px box,
  // desktop size at a 760 px box, a straight line between.
  labelPx: { atBox: [450, 760], size: [19, 37] },
};

export const FOOTER = {
  tagline: 'A real-time voice agent you can interrupt.',
  builtBy: 'Built by Aryan and Samyak',
};
