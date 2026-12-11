/**
 * plainError.js -- what the user sees when something fails, and where the
 * raw error goes instead.
 *
 * Raw failure text ("language model request failed: gemini: stream error
 * 503", an exception name, a route) helps a developer and confuses a user.
 * So screens show a plain sentence, and the raw text goes to console.debug:
 * there for a developer in the browser's devtools (Console, with the
 * "Verbose" level shown), never on screen.
 *
 * The backend's refusals (a 4xx answer's `message`) are written for the
 * user ("No audio yet: record or upload first."), so they are still shown,
 * unless they look technical (looksTechnical): then the plain fallback.
 */

// Only raw failure text has these: a provider's name, exception and stack
// words, HTTP words, a 4xx or 5xx status code, a route ("/x" or "...").
// A false alarm only costs a more general sentence, so it errs that way.
const TECHNICAL = /\b(gemini|groq|cerebras|openrouter|traceback|exception|stack|http|status|api)\b|\w+Error\b|\b[45]\d\d\b|\/\w|\.\.\./i;

export function looksTechnical(text) {
  return TECHNICAL.test(text);
}

/** Keep the raw failure for a developer: console.debug, never the screen. */
export function logRaw(where, raw) {
  if (raw !== null && raw !== undefined && raw !== '') console.debug(`[vaani] ${where}:`, raw);
}

/** `text` when it is a plain sentence the user can read, else `fallback`.
 *  Either way the raw text is logged (logRaw). */
export function plainOr(text, fallback, where) {
  logRaw(where, text);
  if (typeof text !== 'string' || !text.trim() || looksTechnical(text)) return fallback;
  return text.trim();
}
