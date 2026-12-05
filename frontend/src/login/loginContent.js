/**
 * loginContent.js -- every word and colour on the /login page, from the
 * design in docs/design/login-studio-door/ (right side: docs/design/login-v2/,
 * "Sign in v4"). Components only read from here.
 *
 * Two palettes, like the Studio (/talk): PAPER (light) and INK (the app's
 * dark theme, data-theme="dark" on <html>). LoginPage.jsx picks one. The
 * login page is the studio's front door, so both reuse the Studio's own
 * values (talk/talkContent.js); the door-only colours are the design's.
 */

import { INK as STUDIO_INK } from '../talk/talkContent.js';

export const PAPER = {
  '--lg-bg': '#EEE9DF',
  '--lg-text': '#141312',
  '--lg-body': '#3D3A35',     // paragraph text on paper
  '--lg-muted': '#5E5950',    // labels on paper (5.75:1)
  '--lg-faint': '#8A8478',    // the smallest hints
  '--lg-red': '#FF3B1C',      // fills only: lamp, dots, the studio button
  '--lg-red-text': '#B8240A', // red TEXT on paper; #FF3B1C is only ~2.9:1 there
  '--lg-card': '#F6F2EA',     // the alert box
  '--lg-door': '#141312',     // the black studio door
  '--lg-door-text': '#EEE9DF',
  '--lg-door-muted': '#A39D92',
  '--lg-door-faint': '#6E685F',
  '--lg-door-rule': '#2E2B27',
  '--lg-lamp': '#1F1D1A',     // the unlit lamp's glass
  '--lg-lamp-edge': '#3A3631',
  '--lg-lamp-word': '#5E5950', // the unlit "On air" outline
  '--lg-on-red': '#141312',   // text and dots on red (the lit lamp, the studio button)
  '--lg-line': '#141312',     // the hard shadow under the pills
  '--lg-pill': '#FFFFFF',     // the locked pill and the DEV stand-in for Google's button
  '--lg-door-edge': '#141312', // the door's outline: invisible on paper
  '--lg-pass': '#FBF8F2',     // the studio pass card
  '--lg-pass-under': '#CFC6B6', // the pass's soft second edge
  '--lg-grain': '0.08',
};

/** Dark theme. The door stays black; it gets an edge so it reads on ink. */
export const INK = {
  ...PAPER,
  '--lg-bg': STUDIO_INK.bg,
  '--lg-text': STUDIO_INK.text,
  '--lg-body': '#CFC6B6',     // paragraph text on ink (the Studio's paper rule colour)
  '--lg-muted': STUDIO_INK.muted,
  '--lg-faint': '#6E685F',    // the door's faint grey, now on the page too
  '--lg-red-text': STUDIO_INK.redText, // on ink the bright red passes (about 5.2:1)
  '--lg-card': '#1F1D1A',     // the alert box: a shade above the page
  '--lg-door': STUDIO_INK.tapeBg, // darker than the page, like the Studio's tape box
  '--lg-door-edge': STUDIO_INK.tapeEdge,
  '--lg-on-red': STUDIO_INK.onRed,
  '--lg-line': STUDIO_INK.line,
  '--lg-pill': STUDIO_INK.bg, // looks like Google's filled_black button
  '--lg-pass': '#1F1D1A',     // the pass: a shade above the page, like the alert
  '--lg-pass-under': STUDIO_INK.line,
  '--lg-grain': STUDIO_INK.grain,
};

export const TEXT = {
  file: 'File 000 — sign in',
  back: '← Back to the landing page',
  backShort: '← Home',
  ink: 'Ink mode',            // the header toggle's label names what a click does
  paper: 'Paper mode',
  room: 'Room 01 · Vaani',
  timecode: '00:00.00',
  // The last line is outlined ("the mic"); the full stop after it is red.
  title: ['Sign in', 'to take', 'the mic', '.'],
  intro: 'Vaani is invite-only while we build it. Use the Google account on the guest list. The mic stays off until you are in.',
  introShort: 'Invite-only while we build it. Use the Google account on the guest list.',
  checking: 'Google said yes. Now checking your name against the guest list',
  checkingButton: 'Checking your pass',
  onAir: ["You're in, ", '. Opening the studio'],
  goToStudio: 'Go to the studio →',
  pass: 'Studio pass',
  passRoom: 'Room 01',
  footer: ['Signed by Google · session cookie, HttpOnly · sign out from the rail any time', 'Vaani · CPU-first voice agent'],
  noClientId: 'Sign-in is not set up in this copy of the app: VITE_GOOGLE_CLIENT_ID is empty in frontend/.env.local.',
  googleFailed: "Google's sign-in button did not load. Check your connection and reload the page.",
  doorLabel: 'Studio door',
  lampOff: 'On-air lamp, off',
  lampOn: 'On-air lamp, lit',
};

/** Per view: the door's status, the mic line and the step. (v4 dropped the
 *  hint under Google's button: the pass holds only its name and the button.) */
export const VIEWS = {
  off: { door: 'standby', mic: '01 You · mic off until you sign in', step: 'Studio access · step 1 of 2' },
  checking: { door: 'checking pass', mic: '01 You · mic off · checking', step: 'Studio access · step 2 of 2' },
  refused: { door: 'refused', mic: '01 You · mic stays off', step: 'Studio access · step 1 of 2' },
  error: { door: 'no line', mic: '01 You · mic stays off', step: 'Studio access · step 1 of 2' },
  onair: { door: 'on air', mic: '01 You · mic ready', step: 'Studio access · step 2 of 2' },
};

/** The alert box, per reason from loginState.js. */
export const ALERTS = {
  notAllowed: { tag: '403 · not on the list', title: "This account isn't invited.", text: "Google signed you in, but this email is not on Vaani's guest list. Try another account, or ask the team to add this one." },
  unverified: { tag: '403 · email not verified', title: "This email isn't verified.", text: "Google hasn't confirmed this address. Verify it with Google, or use another account." },
  invalidToken: { tag: '401 · token rejected', title: "Google's answer didn't check out.", text: 'The sign-in expired or was cut short. Try again.' },
  googleDown: { tag: '503 · Google unreachable', title: "Couldn't reach Google.", text: 'Nothing is wrong with your account. Check your connection and try again.', door: 'no line to Google' },
  badOrigin: { tag: '403 · origin not allowed', title: "This address isn't allowed.", text: "The server doesn't accept sign-ins from this page's address." },
  serverDown: { tag: 'No answer · Vaani server', title: "Couldn't reach Vaani.", text: "The Vaani server isn't answering. Try again." },
};

/** Heights (px) of the mic line's bars when lit: a fixed, made-up pattern. */
export const BAR_COUNT = 120;
export const LIT_BARS = Array.from({ length: BAR_COUNT }, (_, i) =>
  Math.round(6 + 29 * Math.abs(Math.sin(i * 1.7) * Math.sin(i * 0.37 + 1))));
