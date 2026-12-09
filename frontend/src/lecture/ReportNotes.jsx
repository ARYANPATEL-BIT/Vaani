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
 * Under each topic's sections: its interview questions (ReportQuestions,
 * LECTURE API v0.8; `print` shows every answer outline, for the PDF).
 * The teacher's answer to "which topics did you complete?" (LECTURE API
 * v0.9) comes first, a tag on each topic says Completed or Continues next
 * class, and a completed topic shows "Not taught in this class, important
 * for interviews" (general knowledge, dashed, never from the class). A
 * report from before v0.9 has none of the three.
 * null `study`: a report from before LECTURE API v0.5, or stage 1 failed.
 */

import ReportQuestions from './ReportQuestions.jsx';
import { stateLabel } from './completion.js';
import { NOT_AVAILABLE } from './printView.js';
import { DiscoveredMark, Jump, SectionHead } from './ReportTopics.jsx';

function Completion({ completion }) {
  if (!completion) return null;
  return (
    <div className="lc-completion" aria-label="Topics completed">
      <span className="tk-mono lc-label">Topics completed</span>
      <p className="tk-mono lc-meta">{completion.source}</p>
      <ul>
        {completion.topics.map((t) => (
          <li key={t.key}>
            {t.name}{t.discovered && <> <DiscoveredMark /></>}: <span className={`tk-mono lc-chip lc-done-${t.completed}`}>{t.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Important({ items }) {
  if (items.length === 0) return null;
  return (
    <div className="lc-important" aria-label="Not taught in this class, important for interviews">
      <h4>Not taught in this class, important for interviews <span className="tk-mono lc-label">AI</span></h4>
      <p className="tk-mono lc-meta">General knowledge, not from this lecture.</p>
      <ul>{items.map((i) => <li key={i.concept}><b>{i.concept}</b>: {i.summary}</li>)}</ul>
    </div>
  );
}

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

export default function ReportNotes({ study, onJump, print = false }) {
  if (!study) return null;
  return (
    <section aria-label="Study notes" className="lc-section lc-pr-break">
      <SectionHead title="Study notes" aside="From the transcript, topic by topic" ai />
      <Completion completion={study.completion} />
      {study.topics.length === 0 && <p className="tk-mono lc-meta">No notes could be written.</p>}
      {study.topics.map((t) => (
        <div key={t.key} className="lc-notes-topic">
          <h3 className="tk-cd lc-h3">
            {t.topic}{t.discovered && <> <DiscoveredMark /></>}
            {t.completed !== null && <> <span className={`tk-mono lc-chip lc-done-${t.completed}`}>{stateLabel(t.completed)}</span></>}
          </h3>
          {t.sections.map((s) => (
            <Jump key={s.heading} target={s.target} onJump={onJump} className="lc-note-section" label={`${s.heading}: show in the transcript`}>
              <h4>{s.heading}</h4>
              <ul>{s.points.map((p) => <li key={p}>{p}</li>)}</ul>
            </Jump>
          ))}
          <Important items={t.important} />
          <ReportQuestions questions={t.questions} print={print} />
        </div>
      ))}
      {study.unavailable.length > 0 && (print
        // Paper never carries an error (printView.js): just what is missing.
        ? <p className="tk-mono lc-meta">Study notes for {study.unavailable.join(', ')}: {NOT_AVAILABLE.toLowerCase()}</p>
        : <p className="tk-mono lc-meta">Notes unavailable (the model request failed): {study.unavailable.join(', ')}.</p>)}
      <NotTaught study={study} />
    </section>
  );
}
