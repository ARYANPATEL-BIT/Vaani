/**
 * ResultsSummary -- the report's summary (resultsView.js), under the score:
 *   By lecture        multi mode only: each lecture's score
 *   Strong / Weak     topics at or above, and below, the server's bars
 *   Focus next        what to study next, each with its key points and links
 *                     to the lecture lines that teach it ("at 02:15")
 *   What was missing  the key points answered questions left out
 *   What was wrong    each wrong statement, why, and the correct version
 * `print`: the PDF (InterviewPrint.jsx). Links become their plain labels:
 * paper cannot be clicked.
 */

import { Link } from 'react-router-dom';
import { SectionHead } from '../lecture/ReportTopics.jsx';
import { TEXT } from './interviewContent.js';

const T = TEXT.results;

/** Links to the lecture, or on paper just where they point ("at 02:15"). */
export function Lines({ links, print }) {
  if (links.length === 0) return null;
  if (print) return <span className="tk-mono lc-meta"> {links.map((l) => l.label).join(', ')}</span>;
  return links.map((l) => <Link key={l.key} className="tk-mono iv-link" to={l.href}>{l.label} →</Link>);
}

function ConceptList({ title, rows }) {
  return (
    <section className="lc-section" aria-label={title}>
      <SectionHead title={title} />
      {rows.length === 0 && <p className="tk-mono lc-meta">{T.none}</p>}
      <ul className="iv-concepts">
        {rows.map((r) => (
          <li key={r.key} className="lc-item iv-concept">
            <span className="tk-cd iv-concept-score">{r.score}</span>
            <span><span className="iv-concept-name">{r.concept}</span><span className="tk-mono lc-meta"> {r.where}</span></span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function ResultsSummary({ view, print = false }) {
  return (
    <>
      {view.multi && (
        <section className="lc-section" aria-label={T.perLecture}>
          <SectionHead title={T.perLecture} />
          {view.perLecture.map((l, i) => (
            <div key={l.key} className="lc-item lc-topic-row">
              <span className="tk-cd lc-row-no">{String(i + 1).padStart(2, '0')}</span>
              <span className="lc-row-name">{l.title}</span>
              <div className="lc-bars" aria-hidden="true"><span className="lc-bar-act" style={{ width: `${l.width}%` }} /></div>
              <span className="tk-mono lc-row-min"><b>{l.score}</b> · {l.questions}</span>
            </div>
          ))}
        </section>
      )}
      <ConceptList title={T.strong} rows={view.strong} />
      <ConceptList title={T.weak} rows={view.weak} />
      <section className="lc-section" aria-label={T.focusNext}>
        <SectionHead title={T.focusNext} />
        {view.focusNext.length === 0 && <p className="tk-mono lc-meta">{T.none}</p>}
        <ul className="iv-concepts">
          {view.focusNext.map((c) => (
            <li key={c.key} className="lc-item iv-focus">
              <span className="tk-cd iv-concept-score">{c.score}</span>
              <div>
                <span className="iv-concept-name">{c.concept}</span><span className="tk-mono lc-meta"> {c.where}</span>
                <ul className="lc-fb-list">{c.keyPoints.map((k) => <li key={k}>{k}</li>)}</ul>
                <Lines links={c.links} print={print} />
              </div>
            </li>
          ))}
        </ul>
      </section>
      <section className="lc-section" aria-label={T.missing}>
        <SectionHead title={T.missing} />
        {view.missing.length === 0 && <p className="tk-mono lc-meta">{T.none}</p>}
        {view.missing.map((c) => (
          <div key={c.key} className="lc-item iv-missing">
            <span className="iv-concept-name">{c.concept}</span><span className="tk-mono lc-meta"> {c.where}</span>
            <ul className="lc-fb-list">{c.keyPoints.map((k) => <li key={k}>{k}</li>)}</ul>
          </div>
        ))}
      </section>
      <section className="lc-section" aria-label={T.wrong}>
        <SectionHead title={T.wrong} />
        {view.wrong.length === 0 && <p className="tk-mono lc-meta">{T.none}</p>}
        {view.wrong.map((w) => <Wrong key={`${w.question}-${w.key}`} w={w} print={print} />)}
      </section>
    </>
  );
}

/** One wrong statement: what was said, why it is wrong, the correct version. */
export function Wrong({ w, print }) {
  return (
    <div className="lc-item iv-wrong">
      {w.question && <span className="tk-mono lc-chip">{w.question}</span>}
      <p className="iv-quote">“{w.quote}”</p>
      <p>{w.why}</p>
      <p><span className="tk-mono lc-label">{T.correct}</span> {w.correct} <Lines links={w.links} print={print} /></p>
    </div>
  );
}
