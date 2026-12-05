/**
 * ReportNotes -- "Study notes": per topic, the sections the AI wrote from
 * that topic's own transcript lines only (what the teacher said, in the
 * teacher's order; "[unclear in recording]" where the audio was unclear),
 * laid out to read like class notes: a heading per topic, a sub-heading per
 * section, its points as a list. A section jumps to its first transcript
 * line, so a student can check it against what was said.
 *
 * Then "Not taught in this lecture": the concepts the assessment expected
 * and did not find, each with one AI line on what it is (so students know
 * what to study), and, apart from them, those planned for a later class.
 * null `study`: a report from before LECTURE API v0.5, or stage 1 failed.
 */

import { DiscoveredMark, Jump, SectionHead } from './ReportTopics.jsx';

function NotTaught({ study }) {
  const nothing = study.notCovered.length === 0 && study.later.length === 0;
  return (
    <div className="lc-not-taught" aria-label="Not taught in this lecture">
      <h3 className="tk-cd lc-h3">Not taught in this lecture</h3>
      {nothing && <p className="tk-mono lc-meta">Nothing the assessment expected was left out.</p>}
      {study.notCovered.length > 0 && (
        <>
          <span className="tk-mono lc-label">Not covered: what to study (AI)</span>
          <ul>
            {study.notCovered.map((c) => (
              <li key={c.topic + c.concept}><b>{c.concept}</b> ({c.topic}). {c.whatItIs}</li>
            ))}
          </ul>
        </>
      )}
      {study.later.length > 0 && (
        <>
          <span className="tk-mono lc-label">Planned for a later class</span>
          <ul>
            {study.later.map((c) => <li key={c.topic + c.concept}>{c.concept} ({c.topic})</li>)}
          </ul>
        </>
      )}
    </div>
  );
}

export default function ReportNotes({ study, onJump }) {
  if (!study) return null;
  return (
    <section aria-label="Study notes" className="lc-section lc-pr-break">
      <SectionHead title="Study notes" aside="From the transcript, topic by topic" ai />
      {study.topics.length === 0 && <p className="tk-mono lc-meta">No notes could be written.</p>}
      {study.topics.map((t) => (
        <div key={t.key} className="lc-notes-topic">
          <h3 className="tk-cd lc-h3">{t.topic}{t.discovered && <> <DiscoveredMark /></>}</h3>
          {t.sections.map((s) => (
            <Jump key={s.heading} target={s.target} onJump={onJump} className="lc-note-section" label={`${s.heading}: show in the transcript`}>
              <h4>{s.heading}</h4>
              <ul>{s.points.map((p) => <li key={p}>{p}</li>)}</ul>
            </Jump>
          ))}
        </div>
      ))}
      {study.unavailable.length > 0 && (
        <p className="tk-mono lc-meta">Notes unavailable (the model request failed): {study.unavailable.join(', ')}.</p>
      )}
      <NotTaught study={study} />
    </section>
  );
}
