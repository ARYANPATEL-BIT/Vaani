/**
 * transcriptPref.js -- the ONE place that knows whether the report shows
 * its transcript column (ReportScreen.jsx, the "Transcript" switch).
 *
 * The choice lives in this browser's localStorage, one key per user, the
 * same way introSeen.js keeps "intro seen":
 *   <prefix><email>   signed in with Google
 *   <prefix>local     auth is off on the server (no email)
 * The stored value is "1" (on) or "0" (off). With nothing stored, the
 * default depends on the window: on when it is at least `minWidth` px
 * wide (room for both columns), off below.
 *
 * The prefix and minWidth come from config.js (LECTURE_TRANSCRIPT_KEY,
 * LECTURE_TRANSCRIPT_MIN_WIDTH) through the caller: config.js reads Vite's
 * import.meta.env, which plain node (the test) does not have.
 * getStorage is a function, not the storage: reading window.localStorage
 * itself can throw when site data is blocked, so it happens inside the try.
 */

/** The storage key for this user. */
export function transcriptKey(me, prefix) {
  return prefix + (me && me.email ? me.email : 'local');
}

/** Nothing stored: on for a wide window, off for a narrow one. */
export function defaultTranscriptOn(width, minWidth) {
  return width >= minWidth;
}

/** The stored choice, or the default when there is none or storage fails. */
export function readTranscriptOn(me, width, { prefix, minWidth }, getStorage = () => window.localStorage) {
  try {
    const stored = getStorage().getItem(transcriptKey(me, prefix));
    if (stored === '1') return true;
    if (stored === '0') return false;
  } catch {
    // Storage blocked: fall through to the default.
  }
  return defaultTranscriptOn(width, minWidth);
}

/** Remember the choice. If storage throws, it holds for this visit only. */
export function saveTranscriptOn(me, on, prefix, getStorage = () => window.localStorage) {
  try {
    getStorage().setItem(transcriptKey(me, prefix), on ? '1' : '0');
  } catch {
    // Nothing to do: the switch still works, it is just not remembered.
  }
}

/**
 * How the report opens. A link from the interview results carries
 * ?seg=<segment id> (a whole number): then the transcript column is shown
 * and that line is marked, exactly as a jump from the report does, and the
 * saved choice is NOT changed (only the side-panel button saves). With no
 * ?seg, or one that is not a whole number, the report opens as it always
 * did: the saved choice, nothing marked.
 * Returns { on, highlight }; highlight is ReportScreen's { id, n } or null.
 */
export function openingReport(segParam, savedOn) {
  const id = /^\d+$/.test(segParam ?? '') ? Number(segParam) : null;
  if (id === null) return { on: savedOn, highlight: null };
  return { on: true, highlight: { id, n: 1 } };
}
