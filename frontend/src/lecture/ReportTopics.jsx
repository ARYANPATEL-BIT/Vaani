/**
 * ReportTopics -- "Planned vs actual" (one row per planned topic: its
 * planned and actual bars, the minutes, and the status chip) and "Not
 * found in the recording" (the topics the transcript did not show, and the
 * ones only partly found).
 *
 * Words are LECTURE API v0.2's (reportView.js STATUS_LABEL): found, partly
 * found, not found in the recording. They describe the recording, not the
 * teacher. Also `Jump`, the clickable row used by every report section.
 */

/** A report item: a button that jumps the transcript to `target`, or a
 *  plain row when there is no line to jump to. */
export function Jump({ target, onJump, className = '', label, children }) {
  if (target == null) return <div className={`lc-item ${className}`}>{children}</div>;
  return (
    <button type="button" className={`lc-item lc-hit ${className}`} aria-label={label} onClick={() => onJump(target)}>
      {children}
    </button>
  );
}

export function SectionHead({ title, aside }) {
  return (
    <div className="lc-section-head">
      <h2 className="tk-cd lc-h2">{title}</h2>
      {aside && <span className="tk-mono lc-meta">{aside}</span>}
    </div>
  );
}

export default function ReportTopics({ view, onJump }) {
  if (!view.topics) return null; // the topic step failed: sectionErrors says why
  return (
    <section aria-label="Planned vs actual" className="lc-section">
      <SectionHead title="Planned vs actual" aside="▭ planned · ▬ actual · minutes" />
      {view.topics.map((t, i) => (
        <Jump key={t.idx} target={t.target} onJump={onJump} className="lc-topic-row"
          label={`${t.no} ${t.name}: planned ${t.planned}, actual ${t.actual}, ${t.statusLabel}`}>
          <span className="tk-cd lc-row-no">{t.no}</span>
          <span className="lc-row-name">{t.name}</span>
          <span className="lc-bars" aria-hidden="true">
            <span className="lc-bar-plan" style={{ width: `${t.plannedPct}%` }} />
            <span className="lc-bar-act lc-grow" style={{ width: `${t.actualPct}%`, animationDelay: `${300 + i * 120}ms` }} />
          </span>
          <span className="tk-mono lc-row-min">{t.planned} → <b>{t.actual}</b></span>
          <span className={`tk-mono lc-chip lc-chip-${t.status}`}>{t.statusLabel}</span>
        </Jump>
      ))}
      {view.offTopic && <p className="tk-mono lc-meta">Off the plan: {view.offTopic}.</p>}
    </section>
  );
}

/** "Not found in the recording": a red card per topic not found, a dashed
 *  one per topic partly found. null when there is neither. ReportSections
 *  puts it beside the questions, as in the design. */
export function NotFound({ view, onJump }) {
  if (!view.topics) return null;
  const notFound = view.topics.filter((t) => t.status === 'not_found_in_recording');
  const partly = view.topics.filter((t) => t.status === 'partly_found');
  if (notFound.length === 0 && partly.length === 0) return null;
  return (
    <section aria-label="Not found in the recording" className="lc-section lc-notfound">
      <SectionHead title="Not found in the recording" />
      <div className="lc-notfound-cards">
        {notFound.map((t) => (
          <div key={t.idx} className="lc-card-red">
            <p className="tk-cd">{t.no} {t.name}</p>
            <p className="tk-mono">Planned {t.planned} · found {t.actual}.</p>
          </div>
        ))}
        {partly.map((t) => (
          <Jump key={t.idx} target={t.target} onJump={onJump} className="lc-card-dashed tk-mono"
            label={`Partly found: ${t.no} ${t.name}, ${t.actual} of ${t.planned}`}>
            Partly found: {t.no} {t.name}, {t.actual} of {t.planned}.
          </Jump>
        ))}
      </div>
    </section>
  );
}
