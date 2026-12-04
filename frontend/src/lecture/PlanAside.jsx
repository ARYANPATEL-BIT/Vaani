/**
 * PlanAside -- the right-hand column of the tape, processing and failed
 * screens: the lecture's running order (its topics and planned minutes, as
 * GET /api/lectures/{id} returns them) and one line about this step.
 * Also SourceToggle, the "Record here / Upload a file" switch above the
 * recording and upload screens.
 */

import { TEXT } from './lectureContent.js';

export default function PlanAside({ topics, note }) {
  const total = topics.reduce((sum, t) => sum + t.planned_minutes, 0);
  return (
    <aside className="lc-aside lc-aside-plan" aria-label={TEXT.aside.order}>
      <div className="lc-section-head lc-section-head-plain">
        <h2 className="tk-cd lc-h2">{TEXT.aside.order}</h2>
        <span className="tk-mono lc-count">{TEXT.aside.min(Math.round(total * 10) / 10)}</span>
      </div>
      <ol className="lc-plan">
        {topics.map((t) => (
          <li key={t.idx}>
            <span className="tk-cd lc-order-no">{String(t.idx + 1).padStart(2, '0')}</span>
            <span>{t.name}</span>
            <span className="tk-mono lc-meta">{TEXT.aside.min(t.planned_minutes)}</span>
          </li>
        ))}
      </ol>
      <p className="tk-mono lc-meta lc-aside-note">{note}</p>
    </aside>
  );
}

/** disabled: while a recording or an upload runs, the source cannot change. */
export function SourceToggle({ source, onSource, disabled }) {
  const T = TEXT.source;
  return (
    <div className="tk-seg lc-source" role="group" aria-label={T.group}>
      {[['record', T.record], ['upload', T.upload]].map(([id, label]) => (
        <button key={id} type="button" className="tk-mono tk-seg-btn" aria-pressed={source === id}
          disabled={disabled} onClick={() => onSource(id)}>{label}</button>
      ))}
    </div>
  );
}
