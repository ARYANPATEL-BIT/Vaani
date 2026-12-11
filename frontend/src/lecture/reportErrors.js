/**
 * reportErrors.js -- a report's failed parts (report.errors, contracts.md
 * section 5), as the report page shows them. Pure: node tests it
 * (printView.test.js).
 *
 * The server keeps one entry per part that could not be generated, keyed by
 * what failed: "structure", "expectations", "assessment.<topic idx>",
 * "notes.<topic idx>" (study notes) or "notes" (stage 3, strengths and
 * improvements). Its text is technical ("language model request failed:
 * ..."), so the page shows only a plain sentence naming the part
 * (partFailed). The text is kept as `detail` for console.debug
 * (SectionErrors.jsx), never shown. The print views leave a failed part
 * out (PrintReport.jsx).
 *
 * There is no "Try again": the backend has no route that re-runs a ready
 * lecture's analysis or one part of it (contracts.md section 5).
 */

/** The sentence for one failed part, e.g. 'Study notes for "Friction"'. */
export const partFailed = (part) => `${part} couldn't be made right now. This is usually temporary.`;

/** The part a key names, in words. `names`: topic idx -> topic name. */
export function partName(key, names) {
  const [kind, idx] = key.split('.');
  const topic = idx !== undefined ? names.get(Number(idx)) ?? `topic ${Number(idx) + 1}` : null;
  if (kind === 'structure') return 'Topic structure';
  if (kind === 'expectations') return 'Expectations';
  if (kind === 'assessment' && topic) return `Assessment of "${topic}"`;
  if (kind === 'notes' && topic) return `Study notes for "${topic}"`;
  if (kind === 'notes') return 'Strengths and improvements';
  return 'Part of this report'; // a key this page does not know yet (the key is in the debug log)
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
