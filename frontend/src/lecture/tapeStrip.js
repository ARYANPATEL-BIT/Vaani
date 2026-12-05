/**
 * tapeStrip.js -- lay the report out along the recording's time line, for
 * the dark "tape" strip at the top of the report (TapeStrip.jsx).
 *
 * Fed report v3's `measured` part. The strip is drawn from, per topic, the
 * ids of the transcript segments that belong to it (topics[].segment_ids);
 * the transcript gives each segment its start and end. A topic the analysis
 * found outside the plan (discovered) is numbered "+". So:
 *   1. every segment gets its topic (or "off the plan" when no topic lists it);
 *   2. a block runs from a segment's own start_ms to its own end_ms, so a
 *      pause between two segments is left empty: pauses are not teaching.
 *      Two neighbouring segments of the same topic become one block only
 *      when the pause between them is shorter than joinGapMs (a breath, not
 *      a break);
 *   3. pauses (pauses.items: every gap of pause_s, 20 s, or more; a report
 *      before LECTURE API v0.5 has timing.dead_time instead) and parts that could not be transcribed
 *      (gaps_not_transcribed) are laid over the blocks, where they happened;
 *   4. questions become pins above the strip and louder moments marks below.
 * Every position is a % of the whole tape, so the strip stretches to any
 * width. Every item carries `target`, the segment a click jumps to.
 * Every other ruler tick is marked `minor`: a narrow strip hides those
 * (lectureReport.css), so the labels never run into each other.
 *
 * Pure: no React, tested by lecture.test.js.
 */

import { segmentAt } from './reportView.js';
import { formatTimestamp } from './timeFormat.js';

// Ruler steps to choose from, in seconds: the smallest that gives at most
// MAX_TICKS labels is used, so a 2-minute and a 50-minute tape both read well.
const TICK_STEPS_S = [10, 15, 30, 60, 120, 300, 600, 900, 1800];
const MAX_TICKS = 11;

const span = (a, b) => `${formatTimestamp(a)} to ${formatTimestamp(b)}`;

/** The pauses to lay over the tape: the one pause list, or an older
 *  report's dead time. */
const pausesIn = (report) => report.pauses?.items ?? report.timing.dead_time ?? [];

/** joinGapMs: config.js LECTURE_TAPE_JOIN_MS, passed in so node can test this. */
export function buildTapeStrip(report, segments, { joinGapMs }) {
  const ends = [
    ...segments.map((s) => s.end_ms),
    ...(report.gaps_not_transcribed ?? []).map((g) => g.end_ms),
    ...pausesIn(report).map((d) => d.end_ms),
  ];
  const totalMs = Math.max(1, ...ends);
  const pct = (ms) => (Math.min(Math.max(ms, 0), totalMs) / totalMs) * 100;

  // 1. segment id -> its topic (null topics: the topic step failed).
  const topicOf = new Map();
  for (const t of report.topics ?? []) {
    for (const id of t.segment_ids) topicOf.set(id, t);
  }
  const offLabel = report.topics ? 'Off the plan' : 'Not matched to the plan';

  // 2. one block per segment, joined across a short pause of the same topic.
  const blocks = [];
  for (const s of segments) {
    const topic = topicOf.get(s.id) ?? null;
    const last = blocks[blocks.length - 1];
    if (last && last.topic === topic && s.start_ms - last.endMs < joinGapMs) {
      last.endMs = Math.max(last.endMs, s.end_ms);
      continue;
    }
    blocks.push({ topic, startMs: s.start_ms, endMs: s.end_ms, target: s.id });
  }
  const tapeBlocks = blocks.map((b) => {
    let no = b.topic ? String(b.topic.idx + 1).padStart(2, '0') : '';
    if (b.topic?.discovered) no = '+';
    const name = b.topic?.discovered ? `${b.topic.name} (taught, not in the plan)` : b.topic?.name;
    return {
      key: `b-${b.target}`, // a segment id: unique, unlike a start time
      kind: b.topic ? 'topic' : 'off',
      alt: b.topic ? b.topic.idx % 2 === 1 : false, // every other topic a shade darker
      text: no,
      label: `${b.topic ? `${no} ${name}` : offLabel}, ${span(b.startMs, b.endMs)}`,
      leftPct: pct(b.startMs),
      widthPct: pct(b.endMs) - pct(b.startMs),
      target: b.target,
    };
  });

  // 3. what is laid over the blocks.
  const over = (list, kind, name) => (list ?? []).map((d) => ({
    key: `${kind}-${d.start_ms}`,
    kind,
    label: `${name}, ${span(d.start_ms, d.end_ms)}`,
    leftPct: pct(d.start_ms),
    widthPct: pct(d.end_ms) - pct(d.start_ms),
    target: segmentAt(segments, d.end_ms),
  }));

  // 4. pins and marks.
  const byId = new Map(segments.map((s) => [s.id, s]));
  const pins = (report.questions ?? []).map((q, i) => {
    const target = q.question_segment_ids[0] ?? segmentAt(segments, q.at_ms);
    const text = byId.get(q.question_segment_ids[0])?.text;
    return {
      key: `q-${i}`,
      label: `Question at ${formatTimestamp(q.at_ms)}${text ? `: ${text}` : ''}`,
      leftPct: pct(q.at_ms),
      target,
    };
  });
  const louds = (report.raised_voice ?? []).map((r) => ({
    key: `l-${r.segment_id}`,
    label: `Louder at ${formatTimestamp(r.at_ms)}, +${Math.round(r.db_over_median)} dB`,
    leftPct: pct(r.at_ms),
    target: r.segment_id,
  }));

  const step = (TICK_STEPS_S.find((s) => totalMs / 1000 / s <= MAX_TICKS - 1) ?? TICK_STEPS_S.at(-1)) * 1000;
  const ticks = [];
  for (let ms = 0, i = 0; ms <= totalMs; ms += step, i += 1) {
    ticks.push({ key: ms, label: formatTimestamp(ms), leftPct: pct(ms), minor: i % 2 === 1 });
  }

  return {
    totalMs,
    blocks: tapeBlocks,
    silences: over(pausesIn(report), 'silence', 'Pause'),
    gaps: over(report.gaps_not_transcribed, 'gap', 'Not transcribed'),
    pins,
    louds,
    ticks,
  };
}
