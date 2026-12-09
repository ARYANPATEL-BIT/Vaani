/**
 * InterviewPrint (/interview?id=<id>&print=1) -- the interview report as a
 * plain document, for "Download (PDF)": the browser's print dialog saves it
 * as a PDF (the contract has no PDF route, 7.3).
 *
 * Built like Observe's PrintReport.jsx and on its stylesheet
 * (lecturePrint.css: white page, no buttons, rows never cut in two): the
 * SAME parts as the results screen (Verdict, Counts, ResultsSummary,
 * ResultsQuestions) with `print`, so they show no links and every answer
 * outline is open. Always on paper, whatever the app's theme. Once the
 * report is drawn, window.print() runs after one animation frame, so the
 * dialog never opens on an empty page. An error never prints: a page that
 * could not load the report shows why on screen only (lc-pr-screen-only,
 * hidden in print by lecturePrint.css), and the print dialog never opens.
 */

import { useEffect, useState } from 'react';
import { OBSERVE_PATH } from '../config.js';
import { PAPER } from '../talk/talkContent.js';
import { vars } from '../talk/useInkMode.js';
import ResultsQuestions from './ResultsQuestions.jsx';
import ResultsSummary from './ResultsSummary.jsx';
import { Counts, Verdict } from './ResultsScreen.jsx';
import { getReport } from './interviewApi.js';
import { buildResultsView } from './resultsView.js';
import '../lecture/lecture.css';
import '../lecture/lectureReport.css';
import '../lecture/lecturePrint.css';
import './interview.css';

const STYLE = { ...vars(PAPER), '--tk-bg': '#ffffff', '--tk-wash': '#f3f1ec' };

export default function InterviewPrint({ id }) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let stop = false; // the tab was closed or left before the answer came
    getReport(id).then((res) => {
      if (stop) return;
      if (res.error) setError(res.error);
      else setReport(res.body);
    });
    return () => { stop = true; };
  }, [id]);

  const view = report ? buildResultsView(report, { observePath: OBSERVE_PATH }) : null;
  const ready = view && !view.outdated;

  useEffect(() => {
    if (!ready) return undefined;
    const frame = requestAnimationFrame(() => window.print());
    return () => cancelAnimationFrame(frame);
  }, [ready]);

  let body = <p className="tk-mono lc-meta lc-pr-screen-only">Loading the report…</p>;
  if (error) body = <p className="lc-alert lc-pr-screen-only" role="alert">{error}</p>;
  else if (view?.outdated) body = <p className="lc-alert lc-pr-screen-only" role="alert">This report was made by another version and cannot be printed.</p>;
  else if (ready) {
    body = (
      <>
        <header className="lc-pr-head">
          <p className="tk-mono lc-meta">Mock interview · {view.lectures.join(' · ')} · {view.endedBy}</p>
          <Verdict view={view} />
          <p className="tk-mono lc-meta">{view.counts.counted}{view.counts.rest && ` · ${view.counts.rest}`}</p>
          <Counts view={view} />
        </header>
        <ResultsSummary view={view} print />
        <div className="lc-pr-break" />
        <ResultsQuestions questions={view.questions} print />
      </>
    );
  }

  return (
    <div className="tk lc iv lc-print" style={STYLE}>
      <div className="lc-pr-bar">
        <button type="button" className="tk-mono tk-ghost lc-btn" onClick={() => window.print()} disabled={!ready}>Print or save as PDF</button>
        <button type="button" className="tk-mono tk-ghost lc-btn" onClick={() => window.close()}>Close</button>
      </div>
      <main className="lc-pr-page">{body}</main>
    </div>
  );
}
