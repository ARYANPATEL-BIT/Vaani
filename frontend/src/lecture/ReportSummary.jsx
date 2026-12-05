/**
 * ReportSummary -- "Class summary", the first AI-assessed part of the
 * report (reportView.js summary):
 *   per topic   its minutes, "today's scope" if the plan gave one, and its
 *               concepts as a checklist, each with a chip: covered, not
 *               covered, planned for later or unverified; a discovered
 *               topic is marked "Taught, not in the plan"; the key points
 *   then        the planned topics not found in the recording, and the ones
 *               whose assessment failed
 *   Q&A         each question with the teacher's real answer (copied from
 *               the transcript, never the model's words), what the
 *               recording shows (answer found, deferred, no answer) and the
 *               AI's verdict chip
 * Every row with a transcript line jumps to it (Jump).
 */

import { DiscoveredMark, Jump, SectionHead } from './ReportTopics.jsx';

function Topic({ t, keyPoints, onJump }) {
  return (
    <div className="lc-sum-topic">
      <Jump target={t.target} onJump={onJump} className="lc-sum-head" label={`${t.no} ${t.name}, ${t.minutes}`}>
        <span className="tk-cd lc-row-no">{t.no}</span>
        <span className="lc-row-name">{t.name}{t.discovered && <> <DiscoveredMark /></>}</span>
        <span className="tk-mono lc-row-min">{t.minutes}</span>
      </Jump>
      {t.scope && <p className="tk-mono lc-meta lc-sum-scope">Today&apos;s scope: {t.scope}</p>}
      <ul className="lc-concepts" aria-label={`Concepts of ${t.name}`}>
        {t.concepts.map((c) => (
          <li key={c.text}>
            <Jump target={c.target} onJump={onJump} className="lc-concept" label={`${c.text}: ${c.label}`}>
              <span className={`tk-mono lc-chip ${c.className}`}>{c.label}</span>
              <span>{c.text}</span>
            </Jump>
          </li>
        ))}
      </ul>
      {keyPoints.length > 0 && (
        <div className="lc-sum-points">
          <span className="tk-mono lc-label">Key points taught</span>
          {keyPoints.map((p) => (
            <Jump key={p.point} target={p.target} onJump={onJump} className="lc-point" label={p.point}>{p.point}</Jump>
          ))}
        </div>
      )}
    </div>
  );
}

export function QaRow({ q, onJump, children }) {
  return (
    <Jump target={q.target} onJump={onJump} className="lc-qa-row"
      label={`${q.time}: ${q.question}. ${q.outcomeLabel ?? ''}. ${q.verdictLabel}`}>
      <span className="tk-mono lc-seg-time">{q.time}</span>
      <span>
        <span className="lc-quote">“{q.question}”</span>
        <span className="lc-answer">
          <span className="tk-mono lc-label">Teacher&apos;s answer</span>
          {q.answer ? `“${q.answer}”` : <span className="lc-meta">No answer found in the recording.</span>}
        </span>
        {children}
      </span>
      <span className="lc-qa-chips">
        {q.outcome && <span className={`tk-mono lc-chip lc-chip-${q.outcome}`}>{q.outcomeLabel}</span>}
        {q.verdict && <span className={`tk-mono lc-chip lc-chip-${q.verdict}`}>AI: {q.verdictLabel}</span>}
      </span>
    </Jump>
  );
}

export default function ReportSummary({ summary, onJump }) {
  if (!summary) return null; // stage 1 failed: sectionErrors says why
  const points = summary.keyPoints ?? [];
  return (
    <section aria-label="Class summary" className="lc-section lc-pr-break">
      <SectionHead title="Class summary" ai />
      {summary.topics.length === 0 && <p className="tk-mono lc-meta">No topic could be assessed.</p>}
      {summary.topics.map((t) => (
        <Topic key={t.idx} t={t} keyPoints={points.filter((p) => p.topic === t.name)} onJump={onJump} />
      ))}
      {summary.keyPoints === null && <p className="tk-mono lc-meta">Key points are missing: the notes step failed.</p>}
      {summary.notFound.length > 0 && (
        <div className="lc-notfound-cards">
          {summary.notFound.map((name) => (
            <div key={name} className="lc-card-red">
              <p className="tk-cd">{name}</p>
              <p className="tk-mono">Not found in the recording.</p>
            </div>
          ))}
        </div>
      )}
      {summary.unavailable.length > 0 && (
        <p className="tk-mono lc-meta">Assessment unavailable (the model request failed): {summary.unavailable.join(', ')}.</p>
      )}
      <h3 className="tk-cd lc-h3">Questions and answers</h3>
      {summary.qa.length === 0 && <p className="tk-mono lc-meta">No questions found.</p>}
      {summary.qa.map((q) => <QaRow key={q.time + q.question} q={q} onJump={onJump} />)}
    </section>
  );
}
