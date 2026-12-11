/**
 * ReportFeedback -- "Feedback for the educator", the second AI-assessed
 * part of the report (reportView.js feedback):
 *   needed more time    only topics where a concept was NOT covered (the
 *                       server's rule), each naming exactly those concepts;
 *                       no time comment at all for any other topic
 *   answers to improve  partly correct or incorrect answers: the question,
 *                       the teacher's answer, why, and what a complete
 *                       answer includes
 *   deferred questions  postponed in this lecture, with the transcript's words
 *   tips, strengths, top improvements
 * Every row with a transcript line jumps to it (Jump). A part with nothing
 * in it is left out.
 */

import { QaRow } from './ReportSummary.jsx';
import { Jump, SectionHead } from './ReportTopics.jsx';

function Part({ title, children }) {
  return (
    <div className="lc-fb-part">
      <h3 className="tk-cd lc-h3">{title}</h3>
      {children}
    </div>
  );
}

const List = ({ items }) => <ul className="lc-fb-list">{items.map((x) => <li key={x}>{x}</li>)}</ul>;

export default function ReportFeedback({ feedback, onJump }) {
  if (!feedback) return null;
  const f = feedback;
  const empty = !f.moreTime.length && !f.toImprove.length && !f.deferred.length && !f.tips.length
    && !f.strengths?.length && !f.improvements?.length;
  return (
    <section aria-label="Feedback for the educator" className="lc-section lc-pr-break">
      <SectionHead title="Feedback for the educator" ai />
      {empty && <p className="tk-mono lc-meta">Nothing to add.</p>}
      {f.moreTime.length > 0 && (
        <Part title="Needed more time">
          {f.moreTime.map((t) => (
            <Jump key={t.name} target={t.target} onJump={onJump} className="lc-fb-row"
              label={`${t.name} needed more time: not covered ${t.missing.join(', ')}`}>
              <span className="lc-row-name">{t.name}</span>
              <span className="tk-mono lc-meta">Not covered: {t.missing.join(' · ')}</span>
            </Jump>
          ))}
        </Part>
      )}
      {f.toImprove.length > 0 && (
        <Part title="Answers to improve">
          {f.toImprove.map((q) => (
            <QaRow key={q.time + q.question} q={q} onJump={onJump}>
              <span className="lc-fb-why">{q.explanation}</span>
              <span className="lc-fb-why"><span className="tk-mono lc-label">A complete answer includes</span>{q.include}</span>
            </QaRow>
          ))}
        </Part>
      )}
      {f.deferred.length > 0 && (
        <Part title="Deferred questions">
          {f.deferred.map((q) => <QaRow key={q.time + q.question} q={q} onJump={onJump} />)}
        </Part>
      )}
      {f.tips.length > 0 && (
        <Part title="Tips">
          {f.tips.map((t) => (
            <Jump key={t.topic + t.tip} target={t.target} onJump={onJump} className="lc-fb-row" label={`${t.topic}: ${t.tip}`}>
              <span className="tk-mono lc-meta">{t.topic}</span>
              <span>{t.tip}</span>
            </Jump>
          ))}
        </Part>
      )}
      {f.strengths?.length > 0 && <Part title="Strengths"><List items={f.strengths} /></Part>}
      {f.improvements?.length > 0 && <Part title="Top improvements"><List items={f.improvements} /></Part>}
      {/* strengths === null: that step failed. Named once at the top of the
          page (SectionErrors.jsx); here, and on paper, it is just absent. */}
    </section>
  );
}
