/**
 * ResultsQuestions -- one card per question (resultsView.js questions):
 *   the number, where it comes from, its type and level, the verdict badge
 *   (correct / partly correct / incorrect / not answered) and the score;
 *   the question; your answer; the follow-up and your answer to it (when
 *   the interviewer asked one); the key points marked ("2 covered · 1
 *   missed"); any wrong statements with their correct version; how to
 *   improve; and the answer outline (every key point with its result, your
 *   words that showed it, and where it was taught), collapsed in a
 *   <details> on screen, always open on paper (`print`).
 */

import { SectionHead } from '../lecture/ReportTopics.jsx';
import { TEXT } from './interviewContent.js';
import { Lines, Wrong } from './ResultsSummary.jsx';

const T = TEXT.results;

function KeyPoint({ kp, print }) {
  return (
    <li className="iv-kp">
      <span className={`tk-mono lc-chip ${kp.chip}`}>{kp.label}</span>
      <div>
        <span>{kp.text}</span>
        {/* Keys by place: the same words can be quoted twice. */}
        {kp.quotes.map((quote, i) => <span key={i} className="iv-quote">“{quote}”</span>)}
        <Lines links={kp.links} print={print} />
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
              <span className={`tk-mono lc-chip iv-verdict-chip ${q.verdict.chip}`}>{q.verdict.label}</span>
              <span className="iv-q-score">
                <span className="tk-cd">{q.score.text}</span>
                {q.score.note && <span className="tk-mono lc-meta">{q.score.note}</span>}
              </span>
            </div>
            <p className="iv-q-text">{q.text}</p>
            <div className="iv-answer">
              <span className="tk-mono lc-label">{T.yourAnswer}</span>
              <p>{q.answer ?? <span className="lc-meta">{q.statusLabel}</span>}</p>
            </div>
            {q.followUp && (
              <div className="iv-answer iv-follow-up">
                <span className="tk-mono lc-label">{T.followUp}</span>
                <p className="iv-q-text">{q.followUp}</p>
                <span className="tk-mono lc-label">{T.yourFollowUpAnswer}</span>
                <p>{q.followUpAnswer ?? <span className="lc-meta">{T.followUpUnanswered}</span>}</p>
              </div>
            )}
            {q.marks && <p className="tk-mono lc-meta"><span className="lc-label">{T.keyPoints}</span> {q.marks}</p>}
            {q.wrong.map((w) => <Wrong key={w.key} w={w} print={print} />)}
            {q.improve.length > 0 && (
              <div className="iv-answer">
                <span className="tk-mono lc-label">{T.improve}</span>
                <ul className="lc-fb-list">{q.improve.map((line) => <li key={line}>{line}</li>)}</ul>
              </div>
            )}
            {q.keyPoints.length > 0 && (
              <details className="iv-outline" open={print}>
                <summary className="tk-mono lc-label">{T.outline}</summary>
                <ul>{q.keyPoints.map((kp) => <KeyPoint key={kp.key} kp={kp} print={print} />)}</ul>
              </details>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
