/**
 * PrintReport (/observe?id=<id>&print=1) -- the report as a plain document,
 * for "Download (PDF)": the browser's print dialog saves it as a PDF.
 *
 * The same content as the report page and summary.md, drawn by the SAME
 * section components (ReportTopics, ReportSummary, ReportFeedback) with no
 * onJump, so their rows are plain text, not buttons. ReportNotes gets
 * `print`: every interview question's answer outline is shown, no toggle. Not inside OnAirShell:
 * no rail, no transcript column, no tape strip. Always on paper, whatever
 * the app's theme: the page sets the light palette (useInkMode's vars, PAPER,
 * on a white background) on its own root. lecturePrint.css holds the print
 * rules: white page, no buttons, a page break before each AI section.
 *
 * Once the lecture has loaded and drawn, window.print() opens the dialog.
 * A requestAnimationFrame first lets the browser lay the page out; without
 * it the dialog can open on an empty page.
 */

import { useEffect, useState } from 'react';
import { LECTURE_MAX_SPAN_MIN } from '../config.js';
import { PAPER } from '../talk/talkContent.js';
import { vars } from '../talk/useInkMode.js';
import ReportExpectations from './ReportExpectations.jsx';
import ReportFeedback from './ReportFeedback.jsx';
import ReportNotes from './ReportNotes.jsx';
import ReportSummary from './ReportSummary.jsx';
import ReportTopics, { ReportDelivery, ReportPauses } from './ReportTopics.jsx';
import { getLecture } from './lectureApi.js';
import { buildReportView } from './reportView.js';
import { formatHourMinute as hm, formatWhen } from './timeFormat.js';
import './lecturePrint.css';

const STYLE = { ...vars(PAPER), '--tk-bg': '#ffffff', '--tk-wash': '#f3f1ec' };

export default function PrintReport({ id }) {
  const [lecture, setLecture] = useState(null);
  const [error, setError] = useState(null);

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
    const frame = requestAnimationFrame(() => window.print());
    return () => cancelAnimationFrame(frame);
  }, [ready]);

  let body = <p className="tk-mono lc-meta">Loading the report…</p>;
  if (error) body = <p className="lc-alert" role="alert">{error}</p>;
  else if (view?.outdated) body = <p className="lc-alert" role="alert">This report was made by an earlier version and cannot be printed.</p>;
  else if (ready) {
    const m = view.measured;
    body = (
      <>
        <header className="lc-pr-head">
          <h1 className="tk-cd lc-h1">{lecture.title}</h1>
          <p className="tk-mono lc-meta">
            {lecture.subject} · {lecture.audience} · {formatWhen(lecture.scheduled_start)},
            scheduled {hm(lecture.scheduled_start)}–{hm(lecture.scheduled_end)}
          </p>
          <ReportExpectations e={view.expectations} full />
          <p className="tk-mono lc-note">{view.note}.</p>
        </header>
        <section className="lc-section" aria-label="Timing">
          <h2 className="tk-cd lc-h2">Timing</h2>
          <ul className="lc-fb-list">
            <li>Start: {m.punctuality}</li>
            <li>Length: {m.actual} of {m.scheduled} scheduled</li>
          </ul>
        </section>
        <ReportTopics measured={m} />
        <ReportPauses pauses={m.pauses} />
        <ReportDelivery delivery={m.delivery} />
        <ReportSummary summary={view.summary} />
        <ReportNotes study={view.study} print />
        <ReportFeedback feedback={view.feedback} />
        {view.sectionErrors.map((e) => <p key={e} className="lc-alert">{e}</p>)}
        <p className="tk-mono lc-pr-foot">AI assessment, check against the transcript.</p>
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
