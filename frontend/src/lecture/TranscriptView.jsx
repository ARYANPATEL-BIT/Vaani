/**
 * TranscriptView -- the report's right-hand column: one row per segment,
 * timestamp and text. The segment whose id equals `highlight.id` is marked
 * (a red edge and a fading wash) and scrolled into view. `highlight` is
 * { id, n }: n changes on every click, so clicking the same item twice
 * scrolls twice, and the row's key includes n so the wash plays again.
 * id and hidden come from ReportScreen's "Transcript" switch: hidden keeps
 * the column in the page (the switch's aria-controls names its id) but
 * not drawn.
 */

import { useEffect } from 'react';
import { TEXT } from './lectureContent.js';
import { formatTimestamp } from './timeFormat.js';

const T = TEXT.report;

export default function TranscriptView({ id, hidden, segments, highlight }) {
  // Also when the lines arrive: a report opened with ?seg already has its
  // highlight before the transcript has loaded, so the first run finds no
  // row. A report's lines are loaded once, so without a highlight nothing
  // changes.
  const lineCount = segments.length;
  useEffect(() => {
    if (!highlight) return;
    document.getElementById(`seg-${highlight.id}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [highlight, lineCount]);

  return (
    <aside id={id} hidden={hidden} className="lc-aside lc-transcript" aria-label={T.transcript}>
      <div className="lc-section-head lc-section-head-plain">
        <h2 className="tk-cd lc-h2">{T.transcript}</h2>
        <span className="tk-mono lc-count">{T.lines(segments.length)}</span>
      </div>
      {segments.length === 0 && <p className="tk-mono lc-meta">{T.noSpeech}</p>}
      <ol className="lc-segs">
        {segments.map((s) => {
          const on = highlight?.id === s.id;
          return (
            <li key={on ? `${s.id}-${highlight.n}` : s.id} id={`seg-${s.id}`} className={on ? 'lc-seg lc-seg-on' : 'lc-seg'}>
              <span className="tk-mono lc-seg-time">{formatTimestamp(s.start_ms)}</span>
              <span>{s.text}</span>
            </li>
          );
        })}
      </ol>
      <p className="tk-mono lc-meta lc-aside-note">{T.quotes}</p>
    </aside>
  );
}
