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

// --- Sign input (src/sign/, docs/design/sign-on-air/README.md) ---

/** MediaPipe's wasm and models are served by this app itself, from
 *  public/mediapipe/ (no CDN, no Google storage at run time). They are not
 *  in git: scripts/fetch-mediapipe.mjs copies the wasm from the installed
 *  @mediapipe/tasks-vision (so the JS and the wasm are always the same build)
 *  and downloads the models, hash-checked, before every dev and build run. */
export const MEDIAPIPE_WASM_URL = '/mediapipe/wasm';
/** The hand landmark model (about 7.8 MB). */
export const HAND_MODEL_URL = '/mediapipe/hand_landmarker.task';
/** Where the hand model runs: 'CPU' (the project default) or 'GPU'. A GPU
 *  start that throws falls back to CPU (useHandTracker.js). */
export const HAND_DELEGATE = 'CPU';
/** This many frames in a row whose detection throws stop the camera and
 *  show the error. One bad frame is skipped; a run of them means detection
 *  cannot work here (measured: with WebGL off, every frame throws). */
export const SIGN_DETECT_FAIL_FRAMES = 30;
/** k of k-nearest neighbours: how many stored snapshots vote on a guess. */
export const SIGN_K = 5;
/** The farthest the nearest snapshot may be (in normalised hand sizes) for a
 *  guess to count. A GUESS: not yet tuned with a camera. The dev build shows
 *  the live distance in the lower third so it can be tuned here. */
export const SIGN_MAX_DISTANCE = 0.35;
/** How long the same word must win, without a break, to be accepted. */
export const SIGN_HOLD_MS = 1_000;
/** Snapshots taken per Capture, and the time they are spread over. Frames
 *  with no hand are skipped, so a capture can take longer than this. */
export const SIGN_SNAPSHOTS = 30;
export const SIGN_CAPTURE_MS = 1_500;
/** The zoom from the TV's screen to the full camera box, and its curve. */
export const SIGN_ZOOM_MS = 700;
export const SIGN_ZOOM_EASE = 'cubic-bezier(.6,0,.2,1)';
/** The camera size asked for (the browser may give another). */
export const SIGN_CAMERA_WIDTH = 1280;
export const SIGN_CAMERA_HEIGHT = 720;
/** The longest word that can be taught (the word box stops there). */
export const SIGN_WORD_MAX_CHARS = 40;

// --- ISL mode: Indian Sign Language words (services/sign/, FINDINGS.md) ---

/** Body + both hands in one model (about 13.7 MB, public/mediapipe/ as
 *  above): the layout the ISL model was trained on. */
export const HOLISTIC_MODEL_URL = '/mediapipe/holistic_landmarker.task';
/** Where the holistic model runs: 'CPU' (the project default) or 'GPU',
 *  with the same fallback to CPU. */
export const HOLISTIC_DELEGATE = 'CPU';
/** Above this confidence the top word joins the sentence by itself; at or
 *  below it the three best are shown to pick from. Measured on 110 INCLUDE
 *  clips: 0.90 adds 103 by itself, 5 of them wrong (the model is sure of
 *  itself even when wrong), and leaves 7 to pick, 6 with the right word. */
export const SIGN_ISL_ACCEPT = 0.9;
/** A hold shorter than this is not a sign (a tap): nothing is sent. */
export const SIGN_ISL_MIN_MS = 400;
/** Recording stops by itself here, under the service's max_clip_ms (6000 in
 *  services/sign/config.toml). INCLUDE signs last 1.6 to 4.1 s. */
export const SIGN_ISL_MAX_MS = 5_000;
/** The least time between two frames kept for a sign (about 33 a second at
 *  most; the model reads 25). A 60 fps camera would otherwise give 300 in
 *  5 s, over the service's max_frames (200 in services/sign/config.toml). */
export const SIGN_ISL_FRAME_GAP_MS = 30;

/** A topic name shorter than this many words gets a warning (not an error)
 *  on the lecture form: short names match the transcript poorly. */
export const LECTURE_TOPIC_MIN_WORDS = 3;
/** The plan form's limits, the same as the server's [lecture] max_topics,
 *  max_expectations_chars and max_scope_note_chars (backend/config.toml):
 *  checked here first so the teacher sees the problem beside its field. */
export const LECTURE_MAX_TOPICS = 12;
export const LECTURE_MAX_EXPECTATIONS_CHARS = 1000;
export const LECTURE_MAX_SCOPE_CHARS = 300;
