/**
 * expectationPoints.js -- splits the report's "Expectations" text into
 * points, so the report can show it as a numbered list (ReportExpectations.jsx).
 *
 * The text is free text: typed by the owner in the plan, or written by the
 * AI when the field was left empty. It counts as numbered only when "1."
 * or "1)" opens the text or a line, and every next marker is the next
 * number ("2.", "3." ... or "2)", "3)" ...). Requiring the order is what
 * keeps "about 2.5 hours" or "chapter 3. Then" from being cut in two: a
 * marker that is not the expected next number is just text. A line before
 * "1." (a heading such as "Expectations for this course") is kept as intro.
 *
 * Returns { numbered, intro, points }:
 *   numbered  true when at least two points were found
 *   intro     the text before "1." ('' when there is none, or plain text)
 *   points    the points without their markers (numbered), or the whole
 *             text as one point (plain), or [] (empty text)
 */

// A marker: a number of one or two digits, then "." or ")", then a space,
// at the start of the text or after a space or new line.
const MARKER = /(^|\s)(\d{1,2})[.)]\s+/g;

export function splitExpectations(text) {
  const clean = (text ?? '').trim();
  const plain = { numbered: false, intro: '', points: clean ? [clean] : [] };
  if (!clean) return plain;

  const starts = []; // { at: where the marker begins, body: where its text begins }
  for (const m of clean.matchAll(MARKER)) {
    if (Number(m[2]) !== starts.length + 1) continue; // not the next number: plain text
    const at = m.index + m[1].length;
    starts.push({ at, body: m.index + m[0].length });
  }
  if (starts.length < 2) return plain;
  // "1." must open the text or a line; mid-sentence it is part of the sentence.
  const first = starts[0].at;
  if (first !== 0 && clean[first - 1] !== '\n') return plain;

  const points = starts.map((s, i) => clean.slice(s.body, i + 1 < starts.length ? starts[i + 1].at : undefined).trim());
  return { numbered: true, intro: clean.slice(0, first).trim(), points };
}
