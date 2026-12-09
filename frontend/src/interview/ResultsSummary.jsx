/**
 * ResultsSummary -- the top half of the interview report, below the score:
 *   By lecture          multi mode only: each lecture's questions and score,
 *                       drawn with Observe's minutes-per-topic row and bar
 *   Strongest concepts  scored at or above the server's strong_at
 *   Weakest concepts    below its revise_below
 *   Revise these next   the weakest, each linking to the lecture report at
 *                       the first line where it was taught
 * `view` is buildResultsView's answer (resultsView.js); nothing here
 * computes a number. `print`: no links (a printed page cannot follow them).
 */

import { Link } from 'react-router-dom';
import { SectionHead } from '../lecture/ReportTopics.jsx';
import { TEXT } from './interviewContent.js';

const T = TEXT.results;

function ConceptList({ title, rows, print }) {
  return (
    <section className="lc-section" aria-label={title}>
      <SectionHead title={title} />
      {rows.length === 0 && <p className="tk-mono lc-meta">{T.none}</p>}
      <ul className="iv-concepts">
        {rows.map((r) => (
          <li key={r.key} className="lc-item iv-concept">
            <span className="tk-cd iv-concept-score">{r.score}</span>
            <span>
              <span className="iv-concept-name">{r.concept}</span>
              <span className="tk-mono lc-meta"> {r.where}</span>
            </span>
            {r.href && !print && <Link className="tk-mono iv-link" to={r.href}>{T.taughtAt} →</Link>}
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
              <div className="lc-bars" aria-hidden="true">
                <span className="lc-bar-act" style={{ width: `${l.width}%` }} />
              </div>
              <span className="tk-mono lc-row-min"><b>{l.score}</b> · {l.questions}</span>
            </div>
          ))}
        </section>
      )}
      <ConceptList title={T.strongest} rows={view.strongest} print={print} />
      <ConceptList title={T.weakest} rows={view.weakest} print={print} />
      <ConceptList title={T.revise} rows={view.revise} print={print} />
    </>
  );
}
