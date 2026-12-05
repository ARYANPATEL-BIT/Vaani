/**
 * ReportSections -- the rest of the report, under the topics: the topics
 * not found beside the questions, then open items, silences, louder moments
 * and notes. Each row that points to
 * a transcript line is a button (Jump, in ReportTopics.jsx).
 *
 * Words follow LECTURE API v0.2: a question's outcome is "answer found",
 * "deferred" or "no answer found"; "asked by" is always marked as a guess
 * (the server cannot tell voices apart); "louder" is loudness only, never
 * a reading of mood. A section the server could not build is null and is
 * left out (ReportScreen shows why).
 */

import { Jump, NotFound, SectionHead } from './ReportTopics.jsx';

function Questions({ questions, onJump }) {
  return (
    <section aria-label="Questions" className="lc-section">
      <SectionHead title="Questions" aside={'"Asked by" is a guess: voices are not told apart'} />
      {questions.length === 0 && <p className="tk-mono lc-meta">No questions found.</p>}
      {questions.map((q, i) => (
        <Jump key={i} target={q.target} onJump={onJump} className="lc-q-row"
          label={`${q.time}: ${q.text || 'question'}. ${q.outcomeLabel}. Asked by ${q.askedBy}`}>
          <span className="tk-mono lc-seg-time">{q.time}</span>
          <span>
            <span className="lc-quote">“{q.text || '(text not available)'}”</span>
            <span className="tk-mono lc-by">Asked by: {q.askedBy.replace(' (guess)', '')} <span className="lc-guess">(guess)</span></span>
          </span>
          <span className={`tk-mono lc-chip lc-chip-${q.outcome}`}>{q.outcomeLabel}</span>
        </Jump>
      ))}
    </section>
  );
}

function OpenItems({ items, onJump }) {
  return (
    <section aria-label="Open items" className="lc-section">
      <SectionHead title="Open items" aside="Same subject and class, earlier observations included" />
      {items.map((o, i) => (
        <Jump key={i} target={o.target} onJump={onJump} className="lc-open-row"
          label={`${o.text}. ${o.from}. ${o.status}`}>
          <span className="lc-quote">“{o.text}”</span>
          <span className="tk-mono lc-meta">{o.from}</span>
          <span className={`tk-mono lc-chip lc-chip-${o.status}`}>{o.status}</span>
        </Jump>
      ))}
    </section>
  );
}

export default function ReportSections({ view, onJump }) {
  const { notes } = view;
  return (
    <>
      {/* Side by side on a wide screen, as in the design; one alone takes the
          whole row (lectureReport.css, .lc-pair). */}
      <div className="lc-pair">
        <NotFound view={view} onJump={onJump} />
        {view.questions && <Questions questions={view.questions} onJump={onJump} />}
      </div>
      {view.openItems && view.openItems.length > 0 && <OpenItems items={view.openItems} onJump={onJump} />}
      <div className="lc-grid3 lc-small-sections">
        <section aria-label="Silences" className="lc-section">
          <SectionHead title="Silences" />
          {view.silences.length === 0 && <p className="tk-mono lc-meta">No long silence.</p>}
          {view.silences.map((s) => (
            <Jump key={s.label} target={s.target} onJump={onJump} label={`Silence ${s.label}, ${s.minutes}`}>
              <span className="tk-cd lc-silence">{s.label.replace(' to ', ' – ')}</span>
              <span className="tk-mono lc-meta">{s.minutes} with no speech</span>
            </Jump>
          ))}
        </section>
        <section aria-label="Louder moments" className="lc-section">
          <SectionHead title="Louder" />
          <p className="tk-mono lc-meta">Loudness only, against this recording&apos;s usual level. Not a reading of mood.</p>
          {view.raisedVoice.length === 0 && <p className="tk-mono lc-meta">None.</p>}
          {view.raisedVoice.map((r) => (
            <Jump key={r.time} target={r.target} onJump={onJump} className="tk-mono lc-loud-row"
              label={`Louder at ${r.time}, ${r.db} dB over the usual level`}>
              {r.time} · +{r.db} dB
            </Jump>
          ))}
        </section>
        <section aria-label="Notes" className="lc-section">
          <SectionHead title="Notes" />
          <div className="lc-notes">
            {notes.length === 0 && <p className="tk-mono">Nothing to add.</p>}
            {notes.map((n) => <p key={n} className="tk-mono">{n}</p>)}
          </div>
        </section>
      </div>
    </>
  );
}
