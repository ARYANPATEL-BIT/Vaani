/**
 * ReportScreen -- the "Report" step, built around report v3 (LECTURE API
 * v0.4), with the transcript in the right column:
 *   measured            the lecture line, the verdict ("Late by 4 min."),
 *                       three numbers (length, topics taught, pauses), the
 *                       tape strip and the minutes per topic
 *   Pauses              every silence of 20 s or more (ReportTopics.jsx)
 *   Class summary       ReportSummary.jsx (AI assessment)
 *   Study notes         ReportNotes.jsx (AI, from the transcript), and
 *                       "Not taught in this lecture"
 *   Feedback            ReportFeedback.jsx (AI assessment)
 *   then                questions carried from earlier lectures, and notes
 * Two downloads: "Download (Markdown)" is the server's summary.md (built in
 * code, no model); "Download (PDF)" opens the print view (PrintReport.jsx)
 * in a new tab, which calls the browser's print dialog ("Save as PDF").
 *
 * reportView.js and tapeStrip.js turn the report and the transcript into
 * what is drawn; nothing here computes a number. Every item that points to
 * a transcript line is a button: a click calls jump(id), which sets
 * `highlight`, and TranscriptView scrolls to that line and marks it.
 * highlight is { id, n }: n changes on every click, so clicking the same
 * item twice scrolls twice.
 */

import { Fragment, useMemo, useState } from 'react';
import { LECTURE_MAX_SPAN_MIN, LECTURE_TAPE_JOIN_MS, OBSERVE_PATH } from '../config.js';
import LectureHeader from './LectureHeader.jsx';
import ReportFeedback from './ReportFeedback.jsx';
import ReportNotes from './ReportNotes.jsx';
import ReportSummary from './ReportSummary.jsx';
import ReportTopics, { ReportDelivery, ReportPauses, SectionHead } from './ReportTopics.jsx';
import TapeStrip from './TapeStrip.jsx';
import TranscriptView from './TranscriptView.jsx';
import { summaryUrl } from './lectureApi.js';
import { LAMP } from './lectureContent.js';
import { buildReportView } from './reportView.js';
import { buildTapeStrip } from './tapeStrip.js';
import { formatHourMinute as hm, formatWhen } from './timeFormat.js';

/** "2 h 10 min" -> the numbers big and the units small, as in the other
 *  boxes. Each "number unit" pair is one unbreakable piece, so a narrow box
 *  wraps between "2 h" and "10 min", never inside them. */
function Duration({ text }) {
  // The space between two pairs sits outside them: the only place to break.
  return text.match(/[\d.]+ \S+/g).map((pair, i) => {
    const [n, unit] = pair.split(' ');
    return <Fragment key={pair}>{i > 0 && ' '}<span className="lc-dur">{n}<span> {unit}</span></span></Fragment>;
  });
}

function Stats({ m }) {
  return (
    <dl className="lc-stats">
      <div>
        <dt className="tk-mono">Length</dt>
        <dd className="tk-cd"><Duration text={m.actual} /><span className="lc-stat-of">/ {m.scheduled}</span></dd>
      </div>
      <div>
        <dt className="tk-mono">Topics taught</dt>
        <dd className="tk-cd">{m.taught ?? '–'}<span> / {m.planned ?? '–'} planned</span></dd>
      </div>
      <div className="lc-stats-ink">
        <dt className="tk-mono">Pauses ≥ {m.pauses.minS} s</dt>
        <dd className="tk-cd">{m.pauses.count}<span> · {m.pauses.total}</span></dd>
      </div>
    </dl>
  );
}

/** Under the setup line: the bar every topic was judged against. */
export function Expectations({ e }) {
  return (
    <p className="lc-expect">
      <span className={`tk-mono lc-label${e.inferred ? ' lc-red' : ''}`}>{e.label}</span> {e.text}
    </p>
  );
}

export function Downloads({ id }) {
  // A new tab: the print view has its own page, and printing it leaves this one as it is.
  const openPrint = () => window.open(`${OBSERVE_PATH}?id=${encodeURIComponent(id)}&print=1`, '_blank', 'noopener');
  return (
    <div className="lc-downloads">
      <a className="tk-mono tk-ghost lc-btn" href={summaryUrl(id)} download>Download (Markdown)</a>
      <button type="button" className="tk-mono tk-ghost lc-btn" onClick={openPrint}>Download (PDF)</button>
    </div>
  );
}

export default function ReportScreen({ lecture, segments, error }) {
  const [highlight, setHighlight] = useState(null);
  const view = useMemo(() => buildReportView(lecture.report, lecture.id, { maxOffMin: LECTURE_MAX_SPAN_MIN }, segments), [lecture, segments]);
  const strip = useMemo(() => (view.outdated ? null : buildTapeStrip(lecture.report.measured, segments, { joinGapMs: LECTURE_TAPE_JOIN_MS })), [view, lecture, segments]);
  const jump = (id) => setHighlight((h) => ({ id, n: (h?.n ?? 0) + 1 }));

  return (
    <>
      <LectureHeader step={3} lamp={LAMP.ready} />
      <div className="lc-body">
        <main className="lc-main lc-report">
          {view.outdated ? (
            <p className="lc-alert" role="alert">
              This report was made by an earlier version of Vaani Observe and cannot be shown here.
              Make a new observation and upload the recording again for the new report.
            </p>
          ) : (
            <>
              <div className="lc-verdict-row">
                <div>
                  <span className="tk-mono lc-meta lc-line-block">
                    {lecture.title} · {lecture.subject} · {lecture.audience} · {formatWhen(lecture.scheduled_start)},
                    scheduled {hm(lecture.scheduled_start)}–{hm(lecture.scheduled_end)}
                  </span>
                  <Expectations e={view.expectations} />
                  <h1 className={`tk-cd lc-h1 lc-verdict${view.measured.verdict.long ? ' lc-verdict-long' : ''}`}>
                    {view.measured.verdict.lead} <span className="lc-red lc-verdict-accent">{view.measured.verdict.accent}</span>
                  </h1>
                </div>
                <Stats m={view.measured} />
              </div>
              <Downloads id={lecture.id} />
              {/* The report's note, with every report (contracts.md section 5). */}
              {view.note && <p className="tk-mono lc-note">{view.note}.</p>}
              {error && <p className="lc-alert" role="alert">{error}</p>}
              {view.sectionErrors.map((m) => <p key={m} className="lc-alert" role="alert">{m}</p>)}
              <TapeStrip strip={strip} onJump={jump} />
              <ReportTopics measured={view.measured} onJump={jump} />
              <ReportPauses pauses={view.measured.pauses} onJump={jump} />
              <ReportDelivery delivery={view.measured.delivery} />
              <ReportSummary summary={view.summary} onJump={jump} />
              <ReportNotes study={view.study} onJump={jump} />
              <ReportFeedback feedback={view.feedback} onJump={jump} />
              {view.carried.length > 0 && (
                <section aria-label="Open items" className="lc-section">
                  <SectionHead title="Carried from earlier observations" aside="Same subject and class" />
                  {view.carried.map((o) => (
                    <div key={o.text} className="lc-item lc-open-row">
                      <span className="lc-quote">“{o.text}”</span>
                      <span className={`tk-mono lc-chip lc-chip-${o.status}`}>{o.status}</span>
                    </div>
                  ))}
                </section>
              )}
              {view.notes.length > 0 && (
                <div className="lc-notes">{view.notes.map((n) => <p key={n} className="tk-mono">{n}</p>)}</div>
              )}
            </>
          )}
        </main>
        <TranscriptView segments={segments} highlight={highlight} />
      </div>
    </>
  );
}
