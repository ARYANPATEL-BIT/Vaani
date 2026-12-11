/**
 * Frontend configuration for the Vaani application.
 *
 * All configurable values live here — no hardcoded constants scattered
 * across components. Values that differ between development and production
 * are read from Vite environment variables (import.meta.env).
 *
 * Audio parameters mirror backend/config.toml so the two sides agree.
 */

// --- Server connection ---

// The page and the backend share ONE origin: every backend URL is relative to
// the page. In development Vite's dev server forwards /auth, /health and /ws
// to the backend (the proxy in vite.config.js; its target is
// VAANI_PROXY_TARGET). So nothing here names a host or a port.

/**
 * The WebSocket URL of the session endpoint (backend/vaani/gateway.py), on
 * the page's own host. ws: on an http page, wss: (encrypted) on an https page
 * such as a Cloudflare tunnel: a browser refuses plain ws: from https.
 */
export function sessionSocketUrl() {
  const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${scheme}//${window.location.host}/ws/session`;
}

// --- Sign-in (src/login/, backend/vaani/auth.py) ---

/**
 * The Google OAuth client ID our sign-in button is for. Must be the SAME ID
 * as the backend's VAANI_AUTH__GOOGLE_CLIENT_ID, or the backend rejects the
 * token (wrong audience). Empty: /login shows a message instead of a button.
 * A client ID is public (Google shows it in every sign-in page), not a secret.
 */
export const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || '';

/** Google Identity Services: the script that draws Google's own button. */
export const GIS_SCRIPT_URL = 'https://accounts.google.com/gsi/client';

/** How long the lit "On air" lamp shows after sign-in before /talk opens. */
export const LOGIN_ONAIR_HOLD_MS = 1500;

/**
 * The longest the route gate (login/requireSignIn.js) waits for GET
 * /auth/me before letting the visitor in anyway. A blank page while the
 * server hangs is worse than the socket's own error a moment later.
 */
export const AUTH_CHECK_TIMEOUT_MS = 5000;

// --- Audio parameters (must match backend/config.toml) ---

/** Target sample rate in Hz. Speech models expect 16 kHz. */
export const AUDIO_SAMPLE_RATE = 16_000;

/** Duration of one audio frame in milliseconds. */
export const AUDIO_FRAME_MS = 20;

/**
 * Number of mono samples in one frame.
 * 16 000 samples/s × 0.020 s = 320 samples.
 */
export const AUDIO_FRAME_SAMPLES = AUDIO_SAMPLE_RATE * (AUDIO_FRAME_MS / 1000);

// --- Push-to-talk (docs/contracts.md §2.8) ---

/**
 * How long, after stop is pressed, to wait for the AudioWorklet to hand over
 * the press's last frame before sending ptt.end anyway (src/ptt/pttPress.js).
 * The worklet answers within one render quantum (8 ms at 16 kHz) when the
 * audio thread is running; 300 ms only matters if that thread has stalled.
 */
export const PTT_END_FALLBACK_MS = 300;

// --- Mock interview: click-to-talk (src/interview/talkControl.js) ---

/**
 * A recording longer than this is sent as one piece and goes on into a new
 * one (the auto-split), so the server's per-press cap never cuts it.
 * MUST STAY BELOW the backend's [endpoint] max_utterance_ms (30000 ms,
 * backend/config.toml): past that cap the server ends the press itself and
 * drops every later frame. Change one, check the other.
 */
export const INTERVIEW_SPLIT_AT_MS = 25_000;
/** From this far into a piece, a quiet moment splits it early (cleaner). */
export const INTERVIEW_QUIET_FROM_MS = 20_000;
/** A quiet moment: the mic level stays below INTERVIEW_QUIET_LEVEL this long. */
export const INTERVIEW_QUIET_MS = 300;
/** Mic level (RMS, 0..1, useAudioCapture.readMicLevel) that counts as quiet. */
export const INTERVIEW_QUIET_LEVEL = 0.01;
/** How often the level is read while recording, and the timer updated. */
export const INTERVIEW_TICK_MS = 100;

// --- Lecture mode (docs/contracts.md section 5) ---

/** Lecture mode's page. On screen the mode is called "Observe"; the code,
 *  the folder (src/lecture/) and the API (/api/lectures) keep "lecture".
 *  The old path redirects to the new one (lecture/observeRedirect.js). */
export const OBSERVE_PATH = '/observe';
export const OLD_LECTURE_PATH = '/lecture';
/** The history page: my past conversations and lectures (src/history/). */
export const HISTORY_PATH = '/history';

/** A recording is cut into a complete audio file this often (the backend
 *  needs each chunk to be a whole file). */
export const LECTURE_CHUNK_MS = 30_000;
/** How often the page asks a processing lecture "done yet?". */
export const LECTURE_POLL_MS = 3_000;
/** How often a chunk that failed to send is tried again while recording. */
export const LECTURE_RETRY_MS = 5_000;
/** "End lecture": passes over the retry queue before giving up, and the
 *  pause between two passes. */
export const LECTURE_FINISH_ATTEMPTS = 6;
export const LECTURE_FINISH_PAUSE_MS = 2_000;
/** File types the upload picker offers (the server decides what it decodes). */
/** The report's tape strip: two neighbouring segments of the same topic are
 *  drawn as one block only when the pause between them is shorter than this.
 *  A longer pause stays an empty stretch of tape: pauses are not teaching. */
export const LECTURE_TAPE_JOIN_MS = 5_000;
/** The report's transcript column (transcriptPref.js): the localStorage key
 *  prefix (the full key is <prefix><email>, or <prefix>local with auth off),
 *  and the window width from which the column is on when nothing is stored.
 *  Values as documented in frontend-learning/32-observe-report-fixes.md and
 *  PROJECT.md; the exports themselves were missing from that commit (doc 33). */
export const LECTURE_TRANSCRIPT_KEY = 'vaani.reportTranscript.';
export const LECTURE_TRANSCRIPT_MIN_WIDTH = 1200;
/** The longest a planned lecture may run (end minus start), and how far the
 *  recording's start may be from the scheduled start before the report stops
 *  saying "Late by N min" (it was then recorded on another day or time). */
export const LECTURE_MAX_SPAN_MIN = 180;
export const LECTURE_UPLOAD_ACCEPT = '.mp3,.wav,.m4a,.webm,audio/*';
/** The first-visit intro on /observe (docs/design/lecture-intro.md): the
 *  whole animation, and the plain fade that replaces it when the visitor
 *  asks for reduced motion. Every keyframe % is of LECTURE_INTRO_MS. */
export const LECTURE_INTRO_MS = 4_500;
export const LECTURE_INTRO_FADE_MS = 300;

/** A topic name shorter than this many words gets a warning (not an error)
 *  on the lecture form: short names match the transcript poorly. */
export const LECTURE_TOPIC_MIN_WORDS = 3;
/** The plan form's limits, the same as the server's [lecture] max_topics,
 *  max_expectations_chars and max_scope_note_chars (backend/config.toml):
 *  checked here first so the teacher sees the problem beside its field. */
export const LECTURE_MAX_TOPICS = 12;
export const LECTURE_MAX_EXPECTATIONS_CHARS = 1000;
export const LECTURE_MAX_SCOPE_CHARS = 300;
/** The plan form's cassette label (lecture/TapeLabel.jsx, tapeLabel.js):
 *  the title starts at the first size and shrinks to fit one line, down to
 *  the second, then ends in "...". The meta line (subject, audience, date)
 *  does the same with its own two sizes. In px. */
export const TAPE_TITLE_MAX_PX = 21;
export const TAPE_TITLE_MIN_PX = 11;
export const TAPE_META_MAX_PX = 11;
export const TAPE_META_MIN_PX = 9;

/** The mock interview page (src/interview/, INTERVIEW API v0.1). */
export const INTERVIEW_PATH = '/interview';
/** How often the page asks a planning or scoring interview "done yet?"
 *  (docs/contracts.md 7.1: "every 2 s is plenty"). */
export const INTERVIEW_POLL_MS = 2_000;
/** The setup form's limits, the same as the server's [interview]
 *  max_lectures, min_questions and max_questions (backend/config.toml):
 *  checked here first; the server's values win. */
export const INTERVIEW_MAX_LECTURES = 8;
export const INTERVIEW_MIN_QUESTIONS = 5;
export const INTERVIEW_MAX_QUESTIONS = 15;

/** The pick step's clipboard (ClipPanel.jsx, docs/design/interview-clipboard/
 *  README.md). Sizes in px, times in ms; the CSS reads them as variables
 *  (clipVars in clipboard.js), so this is the one place they live.
 *  The board has a fixed height: when the tickets no longer fit under the
 *  top card, they overlap (ticketStep), never less than ticketShowPx each. */
export const INTERVIEW_CLIP = {
  panelPx: 368,        // the right panel at desktop
  panelNarrowPx: 312,  // the right panel below 1200 px
  boardPx: 440,        // the board's height
  cardTopPx: 24,       // the top card's edge: just under the plate's grommets
  cardPx: 136,         // the top card
  ticketPx: 46,        // one ticket
  gapPx: 10,           // between the top card and the first ticket
  ticketGapPx: 6,      // between tickets while they fit
  ticketShowPx: 26,    // the least of each ticket that stays visible (number, name)
  boardPadPx: 14,      // free space under the last ticket
  tiltDeg: 0.4,        // tickets lean left and right by this much; the card is straight
  panelMs: 450,        // the panel slides in or out
  liftMs: 180,         // the wire swings up
  slideMs: 350,        // the new card slides in
  dropMs: 120,         // the wire drops back
  foldMs: 300,         // the old card folds into a ticket and moves down
  cardGapMs: 450,      // quick clicks: one card at least this long after the last
  removeMs: 300,       // a removed ticket slides out and fades
};
