/**
 * PrintReport (/observe?id=<id>&print=notes | review) -- one of the report's
 * two PDFs as a plain document: the browser's print dialog saves it as a PDF.
 *
 *   notes   "Study notes", for students
 *   review  "Educator review", for the teacher
 * printView.js says which sections each holds, and whether this lecture has
 * each one; a section it does not have prints as its title and "Not
 * available for this lecture." (Missing). An error never prints: the
 * server's error text is not drawn at all, and a page that failed to load
 * shows its message on screen only (lc-pr-screen-only, hidden on paper).
 *
 * The sections are drawn by the SAME components as the report page
 * (ReportTopics, ReportSummary, ReportNotes, ReportFeedback...) with no
 * onJump, so their rows are plain text, not buttons. `print` makes
 * ReportNotes show every interview question's answer outline (paper cannot
 * be pressed) and makes the AI sections say "not available" instead of
 * "the model request failed". Not inside OnAirShell: no rail, no transcript
 * column, no tape strip. Always on paper, whatever the app's theme: the
 * page sets the light palette (useInkMode's vars, PAPER, on a white
 * background) on its own root. lecturePrint.css holds the print rules.
 *
 * Once the lecture has loaded and drawn, window.print() opens the dialog.
 * A requestAnimationFrame first lets the browser lay the page out; without
 * it the dialog can open on an empty page. The document's title (the PDF's
 * suggested file name) names the lecture and which PDF this is.
 */

import { useEffect, useState } from 'react';
import { LECTURE_MAX_SPAN_MIN } from '../config.js';
import { PAPER } from '../talk/talkContent.js';
import { vars } from '../talk/useInkMode.js';
import ReportExpectations from './ReportExpectations.jsx';
import ReportFeedback from './ReportFeedback.jsx';
import ReportNotes from './ReportNotes.jsx';
import ReportSummary from './ReportSummary.jsx';
import ReportTopics, { ReportDelivery, ReportPauses, SectionHead } from './ReportTopics.jsx';
import { getLecture } from './lectureApi.js';
import { NOT_AVAILABLE, PRINTS, printSections } from './printView.js';
import { buildReportView } from './reportView.js';
import { formatHourMinute as hm, formatWhen } from './timeFormat.js';
import './lecturePrint.css';

const STYLE = { ...vars(PAPER), '--tk-bg': '#ffffff', '--tk-wash': '#f3f1ec' };

function Missing({ title }) {
  return (
    <section aria-label={title} className="lc-section lc-pr-missing">
      <SectionHead title={title} />
      <p className="tk-mono lc-meta">{NOT_AVAILABLE}</p>
    </section>
  );
}

/** One section of a PDF, drawn from the report view. */
function Section({ id, view }) {
  const m = view.measured;
  switch (id) {
    case 'topics':
      return (
        <section aria-label="Topics" className="lc-section">
          <SectionHead title="Topics" />
          <ol className="lc-fb-list">{m.topics.map((t) => <li key={t.idx}>{t.name}</li>)}</ol>
        </section>
      );
    case 'study':
      return <ReportNotes study={view.study} print />;
    case 'questions':
      return null; // drawn under each topic's notes (ReportNotes); Missing when none
    case 'expectations':
      return <ReportExpectations e={view.expectations} full />;
    case 'timing':
      return (
        <section aria-label="Timing" className="lc-section">
          <SectionHead title="Timing" />
          <ul className="lc-fb-list">
            <li>Start: {m.punctuality}</li>
            <li>Length: {m.actual} of {m.scheduled} scheduled</li>
          </ul>
        </section>
      );
    case 'minutes':
      return <ReportTopics measured={m} />;
    case 'pauses':
      return <ReportPauses pauses={m.pauses} />;
    case 'delivery':
      return <ReportDelivery delivery={m.delivery} />;
    case 'summary':
      return <ReportSummary summary={view.summary} print />;
    case 'feedback':
      return <ReportFeedback feedback={view.feedback} />;
    case 'evidence':
      return (
        <section aria-label="Evidence check" className="lc-section">
          <SectionHead title="Evidence check" />
          {view.notes.length > 0
            ? <ul className="lc-fb-list">{view.notes.map((n) => <li key={n}>{n}</li>)}</ul>
            : <p className="tk-mono lc-meta">Every AI finding points to real transcript lines.</p>}
        </section>
      );
    default:
      return null;
  }
}

export default function PrintReport({ id, kind }) {
  const [lecture, setLecture] = useState(null);
  const [error, setError] = useState(null);
  const print = PRINTS[kind];

  useEffect(() => {
    let stop = false; // the tab was closed or left before the answer came
    getLecture(id).then((res) => {
      if (stop) return;
      if (res.error) setError(res.error);
      else if (!res.body.report) setError('This observation has no report yet.');
      else setLecture(res.body);
    });
    return () => { stop = true; };
  }, [id]);

  const view = lecture ? buildReportView(lecture.report, lecture.id, { maxOffMin: LECTURE_MAX_SPAN_MIN }) : null;
  const ready = view && !view.outdated;

  useEffect(() => {
    if (!ready) return undefined;
    document.title = `${lecture.title} - ${print.title}`;
    const frame = requestAnimationFrame(() => window.print());
    return () => cancelAnimationFrame(frame);
  }, [ready, lecture, print]);

  // Not ready: a message for the screen only. Paper never shows an error.
  let body = <p className="tk-mono lc-meta lc-pr-screen-only">Loading the report…</p>;
  if (error) body = <p className="lc-alert lc-pr-screen-only" role="alert">{error}</p>;
  else if (view?.outdated) {
    body = <p className="lc-alert lc-pr-screen-only" role="alert">This report was made by an earlier version and cannot be printed.</p>;
  } else if (ready) {
    body = (
      <>
        <header className="lc-pr-head">
          <p className="tk-mono lc-label">{print.title}</p>
          <h1 className="tk-cd lc-h1">{lecture.title}</h1>
          <p className="tk-mono lc-meta">
            {lecture.subject} · {lecture.audience} · {formatWhen(lecture.scheduled_start)},
            scheduled {hm(lecture.scheduled_start)}–{hm(lecture.scheduled_end)}
          </p>
          {kind === 'review' && view.note && <p className="tk-mono lc-note">{view.note}.</p>}
        </header>
        {printSections(view, kind).map((s) => (s.ok
          ? <Section key={s.id} id={s.id} view={view} />
          : <Missing key={s.id} title={s.title} />))}
        <p className="tk-mono lc-pr-foot">AI-written parts: check them against the transcript.</p>
      </>
    );
  }

  return (
    <div className="tk lc lc-print" style={STYLE}>
      <div className="lc-pr-bar">
        <button type="button" className="tk-mono tk-ghost lc-btn" onClick={() => window.print()} disabled={!ready}>Print or save as PDF</button>
        <button type="button" className="tk-mono tk-ghost lc-btn" onClick={() => window.close()}>Close</button>
      </div>
      <main className="lc-pr-page">{body}</main>
    </div>
  );
}
