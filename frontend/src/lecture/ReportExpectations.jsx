/**
 * ReportExpectations -- the "Expectations" box under the report's lecture
 * line (docs/design/observe-report/README.md): the bar every topic was
 * judged against (reportView.js expectationsOf).
 *
 * expectationPoints.js decides the shape:
 *   heading   one title, left: the line before "1." if the text has one,
 *             else the word "Expectations"; then "AI-inferred" (red) when
 *             the AI wrote the bar. The count is on the button only.
 *   numbered  folded: "01" and the
 *             first point, cut to two lines, and "Show all N ↓". Opened:
 *             every point as an ordered list (two columns when the box is
 *             wide, a CSS container query) and "Show less ↑"
 *   plain     the paragraph cut to three lines, with "Show all ↓" only
 *             when the text really is longer than that
 * The button is a real <button>: aria-expanded says whether the text is
 * opened, aria-controls names the block it opens.
 *
 * full: the print view (PrintReport.jsx) shows everything, with no button.
 */

import { useEffect, useId, useRef, useState } from 'react';
import { splitExpectations } from './expectationPoints.js';
import { TEXT } from './lectureContent.js';

const T = TEXT.report;
const no = (i) => String(i + 1).padStart(2, '0'); // 0 -> "01"

export default function ReportExpectations({ e, full = false }) {
  const { numbered, intro, points } = splitExpectations(e.text);
  const [open, setOpen] = useState(full);
  const [cut, setCut] = useState(false); // plain text: longer than its three lines?
  const textRef = useRef(null);
  const bodyId = useId();

  // Plain text only, while folded: is the paragraph cut? The observer calls
  // back once when it starts, then whenever the paragraph's box changes size
  // (a narrower window, or the transcript column shown or hidden), so the
  // button appears or goes away with the layout.
  useEffect(() => {
    const el = textRef.current;
    if (numbered || open || !el) return undefined;
    const observer = new ResizeObserver(() => setCut(el.scrollHeight > el.clientHeight + 1));
    observer.observe(el);
    return () => observer.disconnect();
  }, [numbered, open, e.text]);

  if (points.length === 0) return null;

  // e.label ("Expectations (AI-inferred)") stays in reportView.js for its
  // test; the box shows the same signal as its own note after the title.
  const title = intro || T.expectations;
  const showButton = !full && (numbered || cut || open);
  let body;
  if (numbered && open) {
    // In two columns (lectureReport.css) the second one starts at point `rows`.
    const rows = Math.ceil(points.length / 2);
    body = (
      <ol className="lc-expect-list" style={{ '--rows': rows }}>
        {points.map((p, i) => (
          <li key={i} className={i === rows ? 'lc-col2-top' : undefined}>
            <span className="tk-cd lc-expect-no">{no(i)}</span><span>{p}</span>
          </li>
        ))}
      </ol>
    );
  } else if (numbered) {
    body = <p className="lc-expect-text lc-clamp-2"><span className="tk-cd lc-expect-no">{no(0)}</span> {points[0]}</p>;
  } else {
    body = <p ref={textRef} className={`lc-expect-text${open ? '' : ' lc-clamp-3'}`}>{points[0]}</p>;
  }

  return (
    <div className="lc-expect">
      <div className="lc-expect-top">
        <span className="tk-cd lc-expect-title">{title}</span>
        {e.inferred && <span className="tk-mono lc-expect-note">{T.inferred}</span>}
      </div>
      <div id={bodyId}>{body}</div>
      {showButton && (
        <button type="button" className="tk-mono lc-expect-btn" aria-expanded={open} aria-controls={bodyId}
          onClick={() => setOpen((o) => !o)}>
          {open ? T.showLess : T.showAll(numbered ? points.length : 0)}
        </button>
      )}
    </div>
  );
}
