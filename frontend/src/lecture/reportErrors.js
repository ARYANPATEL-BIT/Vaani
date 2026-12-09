/**
 * reportErrors.js -- a report's failed parts (report.errors, contracts.md
 * section 5), as the report page shows them. Pure: node tests it
 * (printView.test.js).
 *
 * The server keeps one entry per part that could not be generated, keyed by
 * what failed: "structure", "expectations", "assessment.<topic idx>",
 * "notes.<topic idx>" (study notes) or "notes" (stage 3, strengths and
 * improvements). Its text is technical ("the model's TopicJudgement reply
 * was invalid twice: ..."), so the page leads with a plain sentence naming
 * the part, and keeps the text behind a "Details" toggle. The print views
 * never show either (printView.js).
 */

export const PART_FAILED = "this part couldn't be generated for this lecture.";

/** The part a key names, in words. `names`: topic idx -> topic name. */
export function partName(key, names) {
  const [kind, idx] = key.split('.');
  const topic = idx !== undefined ? names.get(Number(idx)) ?? `topic ${Number(idx) + 1}` : null;
  if (kind === 'structure') return 'Topic structure';
  if (kind === 'expectations') return 'Expectations';
  if (kind === 'assessment' && topic) return `Assessment of "${topic}"`;
  if (kind === 'notes' && topic) return `Study notes for "${topic}"`;
  if (kind === 'notes') return 'Strengths and improvements';
  return key; // a part this page does not know yet: its key, still readable
}

/** [{ key, part, detail }], one per failed part, in the server's order.
 *  `topics`: report.measured.topics (null when stage 1 failed). */
export function errorParts(errors, topics) {
  const names = new Map((topics ?? []).map((t) => [t.idx, t.name]));
  return Object.entries(errors ?? {}).map(([key, detail]) => ({
    key,
    part: partName(key, names),
    detail: String(detail),
  }));
}
