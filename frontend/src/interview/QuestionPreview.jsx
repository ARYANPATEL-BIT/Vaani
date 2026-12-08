/**
 * QuestionPreview -- the planned questions as plain text, on the planned
 * screen, until live interviews are built (then this file is deleted and
 * its one line in PlannedScreen.jsx removed). Only what GET
 * /api/interviews/{id} shows before the interview ends: number, text, type,
 * difficulty and the concept it asks about. Hints and key points are the
 * answer, and the server keeps them back until it has ended.
 */

import { SectionHead } from '../lecture/ReportTopics.jsx';
import { TEXT } from './interviewContent.js';

export default function QuestionPreview({ questions }) {
  return (
    <section className="lc-section" aria-label={TEXT.planned.listTitle}>
      <SectionHead title={TEXT.planned.listTitle} aside={`${questions.length}`} />
      <ol className="iv-qs">
        {questions.map((q) => (
          <li key={q.key} className="lc-item iv-q">
            <div className="iv-q-head">
              <span className="tk-cd iv-q-no">{q.no}</span>
              {/* Keys by place: two chips can carry the same words. */}
              {q.sources.map((s, i) => <span key={i} className="tk-mono lc-chip">{s}</span>)}
              {q.tags.map((t, i) => <span key={i} className="tk-mono lc-chip lc-chip-deferred">{t}</span>)}
            </div>
            <p className="iv-q-text">{q.text}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}
