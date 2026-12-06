/**
 * ReportTopics -- "Minutes per topic", the measured part of the report: one
 * row per topic with a bar of the time it actually took (all bars on one
 * scale), its share of the session, and "Taught, not in the plan" for a
 * topic the analysis found outside the plan. No planned minutes: a plan
 * names topics, not how long each should take. Then off-topic time.
 *
 * Also the two pieces every report section uses: `Jump`, a row that scrolls
 * the transcript to its line, and `SectionHead`.
 */

/** A report item: a button that jumps the transcript to `target`, or a
 *  plain row when there is no line to jump to, or no transcript to jump in
 *  (the print view passes no onJump). */
export function Jump({ target, onJump, className = '', label, children }) {
  if (target == null || !onJump) return <div className={`lc-item ${className}`}>{children}</div>;
  return (
    <button type="button" className={`lc-item lc-hit ${className}`} aria-label={label} onClick={() => onJump(target)}>
      {children}
    </button>
  );
}

export function SectionHead({ title, aside, ai = false }) {
  return (
    <div className="lc-section-head">
      <h2 className="tk-cd lc-h2">{title}</h2>
      {ai && <span className="tk-mono lc-chip lc-chip-ai">AI assessment</span>}
      {aside && <span className="tk-mono lc-meta">{aside}</span>}
    </div>
  );
}

/** "Pauses": every silence of the report's pause rule (20 s or more), as
 *  "12:40 to 13:05 (25 s)", with the count and the total. Each row jumps to
 *  the line after the pause. Measured, not AI. */
export function ReportPauses({ pauses, onJump }) {
  return (
    <section aria-label="Pauses" className="lc-section">
      <SectionHead title="Pauses" aside={`Measured · ${pauses.minS} s or more without speech`} />
      <p className="tk-mono lc-meta">
        {pauses.count === 0 ? 'No pause.' : `${pauses.count} ${pauses.count === 1 ? 'pause' : 'pauses'}, ${pauses.total} in all.`}
      </p>
      {pauses.items.map((p) => (
        <Jump key={p.label} target={p.target} onJump={onJump} className="tk-mono lc-pause-row" label={`Pause ${p.label}`}>
          {p.label}
        </Jump>
      ))}
    </section>
  );
}

/** "Delivery (measured)": pace, loudness and pitch as factual sentences,
 *  computed in code from the audio (never the AI, never a feeling). */
export function ReportDelivery({ delivery }) {
  if (!delivery) return null; // a report from before the section existed
  return (
    <section aria-label="Delivery (measured)" className="lc-section">
      <SectionHead title="Delivery (measured)" aside="Measured · pace, loudness and pitch from the audio" />
      {delivery.lines
        ? <ul className="lc-fb-list">{delivery.lines.map((l) => <li key={l}>{l}</li>)}</ul>
        : <p className="tk-mono lc-meta">Not measured for this recording.</p>}
    </section>
  );
}

export function DiscoveredMark() {
  return <span className="tk-mono lc-chip lc-chip-discovered">Taught, not in the plan</span>;
}

export default function ReportTopics({ measured, onJump }) {
  if (!measured.topics) return null; // stage 1 failed: sectionErrors says why
  return (
    <section aria-label="Minutes per topic" className="lc-section">
      <SectionHead title="Minutes per topic" aside="Measured · speech time · share of the session" />
      {measured.topics.map((t, i) => (
        <Jump key={t.idx} target={t.target} onJump={onJump} className="lc-topic-row"
          label={`${t.no} ${t.name}: ${t.minutes}, ${t.share} of the session`}>
          <span className="tk-cd lc-row-no">{t.no}</span>
          <span className="lc-row-name">{t.name}{t.discovered && <> <DiscoveredMark /></>}</span>
          <span className="lc-bars" aria-hidden="true">
            <span className="lc-bar-act lc-grow" style={{ width: `${t.pct}%`, animationDelay: `${300 + i * 120}ms` }} />
          </span>
          <span className="tk-mono lc-row-min"><b>{t.minutes}</b> · {t.share}</span>
        </Jump>
      ))}
      {measured.offTopic && <p className="tk-mono lc-meta">Off topic: {measured.offTopic}.</p>}
    </section>
  );
}
