/**
 * ResultsQuestions -- the report's questions, one block each:
 *   the number, its concept chips, type and difficulty, and the score with
 *   its note ("Capped at 50%: a hint was used", "Not scored")
 *   the question, then the student's answer word for word in a box (and the
 *   follow-up with its answer, when there was one)
 *   the model answer outline: the key points the lecture taught, each with
 *   its result chip (covered / partly / missed), the student's words that
 *   earned it, and a link to the lecture report at the lines that taught it
 * `questions` comes from buildResultsView (resultsView.js). `print`: no
 * links, as in ResultsSummary.
 */

import { Link } from 'react-router-dom';
import { SectionHead } from '../lecture/ReportTopics.jsx';
import { TEXT } from './interviewContent.js';

const T = TEXT.results;

function KeyPoint({ kp, print }) {
  return (
    <li className="iv-kp">
      <span className={`tk-mono lc-chip ${kp.chip}`}>{kp.label}</span>
      <div>
        <span>{kp.text}</span>
        {/* Keys by place: the same words can be quoted twice. */}
        {kp.quotes.map((quote, i) => <span key={i} className="iv-quote">“{quote}”</span>)}
        {!print && kp.links.map((l) => <Link key={l.key} className="tk-mono iv-link" to={l.href}>{l.label} →</Link>)}
      </div>
    </li>
  );
}

export default function ResultsQuestions({ questions, print = false }) {
  return (
    <section className="lc-section" aria-label={T.questions}>
      <SectionHead title={T.questions} aside={`${questions.length}`} />
      <ol className="iv-qs">
        {questions.map((q) => (
          <li key={q.key} className="lc-item iv-q">
            <div className="iv-q-head">
              <span className="tk-cd iv-q-no">{q.no}</span>
              {q.sources.map((s, i) => <span key={i} className="tk-mono lc-chip">{s}</span>)}
              {q.tags.map((t, i) => <span key={i} className="tk-mono lc-chip lc-chip-deferred">{t}</span>)}
              <span className="iv-q-score">
                <span className="tk-cd">{q.score.text}</span>
                {q.score.note && <span className="tk-mono lc-meta">{q.score.note}</span>}
              </span>
            </div>
            <p className="iv-q-text">{q.text}</p>
            <span className={`tk-mono iv-status iv-status-${q.status}`}>{q.statusLabel}</span>
            {q.answer && (
              <div className="iv-answer">
                <span className="tk-mono lc-label">{T.yourAnswer}</span>
                <p>{q.answer}</p>
              </div>
            )}
            {q.followUp && (
              <div className="iv-answer">
                <span className="tk-mono lc-label">{T.followUp}: {q.followUp.question}</span>
                <p>{q.followUp.answer || '—'}</p>
              </div>
            )}
            {q.keyPoints.length > 0 && (
              <div className="iv-outline">
                <span className="tk-mono lc-label">{T.outline}</span>
                <ul>{q.keyPoints.map((kp) => <KeyPoint key={kp.key} kp={kp} print={print} />)}</ul>
              </div>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
