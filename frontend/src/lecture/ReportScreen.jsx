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
 * Three downloads: "Download (Markdown)" is the server's summary.md (built
 * in code, no model). The two PDFs open a print view (PrintReport.jsx) in a
 * new tab, which calls the browser's print dialog ("Save as PDF"): "study
 * notes" for students and "educator review" for the teacher (printView.js
 * says what each holds).
 * A part the analysis could not generate is named at the top in a plain
 * sentence; its technical text goes to console.debug only (SectionErrors.jsx).
 *
 * reportView.js and tapeStrip.js turn the report and the transcript into
 * what is drawn; nothing here computes a number. Every item that points to
 * a transcript line is a button: a click calls jump(id), which sets
 * `highlight`, and TranscriptView scrolls to that line and marks it.
 * highlight is { id, n }: n changes on every click, so clicking the same
 * item twice scrolls twice.
 *
 * A link from the interview results opens the report with ?seg=<id>: the
 * transcript is shown and that line marked, as a jump (transcriptPref.js
 * openingReport). Without ?seg the report opens exactly as before.
 *
 * The side-panel button (PanelButton, docs/design/observe-report/README.md)
 * shows or hides the transcript column; transcriptPref.js keeps the choice
 * per user. A jump turns the column on first, without saving that: only
 * the button changes the saved choice.
 */

import { Fragment, useMemo, useState } from 'react';
import { useLoaderData, useSearchParams } from 'react-router-dom';
import {
  LECTURE_MAX_SPAN_MIN, LECTURE_TAPE_JOIN_MS, LECTURE_TRANSCRIPT_KEY, LECTURE_TRANSCRIPT_MIN_WIDTH, OBSERVE_PATH,
} from '../config.js';
import LectureHeader from './LectureHeader.jsx';
import ReportExpectations from './ReportExpectations.jsx';
import ReportFeedback from './ReportFeedback.jsx';
import ReportNotes from './ReportNotes.jsx';
import ReportSummary from './ReportSummary.jsx';
import ReportTopics, { ReportDelivery, ReportPauses, SectionHead } from './ReportTopics.jsx';
import SectionErrors from './SectionErrors.jsx';
import TapeStrip from './TapeStrip.jsx';
import TranscriptView from './TranscriptView.jsx';
import { summaryUrl } from './lectureApi.js';
import { LAMP, TEXT } from './lectureContent.js';
import { PRINTS } from './printView.js';
import { buildReportView } from './reportView.js';
import { buildTapeStrip } from './tapeStrip.js';
import { formatHourMinute as hm, formatWhen } from './timeFormat.js';
import { openingReport, readTranscriptOn, saveTranscriptOn } from './transcriptPref.js';

const TRANSCRIPT_ID = 'lc-transcript';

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

/** The side-panel button. It is drawn ONCE, in .lc-body and outside both
 *  columns, at a fixed spot (lectureReport.css .lc-panel-btn): the right end
 *  of the transcript's heading row when the column is shown, the right end
 *  of the lecture line when it is hidden. Because it is the same element in
 *  the same place in the page either way, React never re-creates it, so
 *  keyboard focus stays on it after a click with no extra code.
 *  aria-pressed: a screen reader says "Hide transcript, toggle button,
 *  pressed". The icon: a rounded square with a bar on its right, the bar
 *  filled while the transcript is shown and a line while it is hidden. */
function PanelButton({ on, onChange }) {
  const label = on ? TEXT.report.hideTranscript : TEXT.report.showTranscript;
  return (
    <button type="button" className="lc-panel-btn" aria-pressed={on} aria-label={label} title={label}
      aria-controls={TRANSCRIPT_ID} onClick={() => onChange(!on)}>
      <svg width="20" height="18" viewBox="0 0 20 18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5">
        <rect x="1" y="1" width="18" height="16" rx="3.5" />
        {on
          ? <path d="M12 1h3.5A3.5 3.5 0 0 1 19 4.5v9a3.5 3.5 0 0 1-3.5 3.5H12z" fill="currentColor" />
          : <path d="M12.5 1v16" />}
      </svg>
    </button>
  );
}

export function Downloads({ id }) {
  // A new tab: the print view has its own page, and printing it leaves this one as it is.
  const openPrint = (kind) => window.open(`${OBSERVE_PATH}?id=${encodeURIComponent(id)}&print=${kind}`, '_blank', 'noopener');
  return (
    <div className="lc-downloads">
      <a className="tk-mono tk-ghost lc-btn" href={summaryUrl(id)} download>Download (Markdown)</a>
      {['notes', 'review'].map((kind) => (
        <button key={kind} type="button" className="tk-mono tk-ghost lc-btn" onClick={() => openPrint(kind)}>{PRINTS[kind].button}</button>
      ))}
    </div>
  );
}

export default function ReportScreen({ lecture, segments, error }) {
  // What the sign-in gate returned for this route (LecturePage.jsx): the key is per user.
  const me = useLoaderData();
  const [params] = useSearchParams();
  const prefs = { prefix: LECTURE_TRANSCRIPT_KEY, minWidth: LECTURE_TRANSCRIPT_MIN_WIDTH };
  // Decided once, when the report opens (a function, so not on every
  // render): the saved transcript choice, or, for a link from the interview
  // results (?seg=<id>), the column shown with that line marked, as a jump
  // does. Nothing is saved here: only the side-panel button saves.
  const [opening] = useState(() => openingReport(params.get('seg'), readTranscriptOn(me, window.innerWidth, prefs)));
  const [highlight, setHighlight] = useState(opening.highlight);
  const [showTranscript, setShowTranscript] = useState(opening.on);
  const toggleTranscript = (on) => {
    setShowTranscript(on);
    saveTranscriptOn(me, on, LECTURE_TRANSCRIPT_KEY);
  };
  const view = useMemo(() => buildReportView(lecture.report, lecture.id, { maxOffMin: LECTURE_MAX_SPAN_MIN }, segments), [lecture, segments]);
  const strip = useMemo(() => (view.outdated ? null : buildTapeStrip(lecture.report.measured, segments, { joinGapMs: LECTURE_TAPE_JOIN_MS })), [view, lecture, segments]);
  // Both updates land in one render: the column appears with the line
  // already marked, then TranscriptView's effect scrolls to it.
  const jump = (id) => {
    setShowTranscript(true);
    setHighlight((h) => ({ id, n: (h?.n ?? 0) + 1 }));
  };

  return (
    <>
      <LectureHeader step={3} lamp={LAMP.ready} />
      <div className={`lc-body lc-body-report${showTranscript ? '' : ' lc-tx-off'}`}>
        {/* First in the page order: the first thing Tab reaches after the header. */}
        <PanelButton on={showTranscript} onChange={toggleTranscript} />
        <main className="lc-main lc-report">
          {view.outdated ? (
            <p className="lc-alert" role="alert">
              This report was made by an earlier version of Vaani Observe and cannot be shown here.
              Make a new observation and upload the recording again for the new report.
            </p>
          ) : (
            <>
              <span className="tk-mono lc-meta lc-line-block lc-report-line">
                {lecture.title} · {lecture.subject} · {lecture.audience} · {formatWhen(lecture.scheduled_start)},
                scheduled {hm(lecture.scheduled_start)}–{hm(lecture.scheduled_end)}
              </span>
              <ReportExpectations e={view.expectations} />
              <div className="lc-verdict-row">
                <div>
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
              <SectionErrors parts={view.sectionErrors} />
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
        <TranscriptView id={TRANSCRIPT_ID} hidden={!showTranscript} segments={segments} highlight={highlight} />
      </div>
    </>
  );
}
