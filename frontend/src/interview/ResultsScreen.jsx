/**
 * ResultsScreen -- a scored interview's report (report version 2,
 * docs/contracts.md 7.3), laid out like Observe's report:
 *   the lectures and how it ended, the score as the big verdict ("62.5%
 *   scored."), three numbers (answered, skipped, hints), the rest in a line
 *   Download (Markdown): the server's report.md; Download (PDF): the print
 *   view (InterviewPrint.jsx) in a new tab, which opens the print dialog
 *   ResultsSummary.jsx    strong and weak topics, focus next, what was
 *                         missing, what was wrong
 *   ResultsQuestions.jsx  one card per question
 * buildResultsView (resultsView.js) turns the report into what is drawn.
 * Links to a lecture line go to /observe?id=<lecture>&seg=<line>, which
 * opens that report with the line marked (ReportScreen.jsx).
 * A report of an older version: the server answers 409
 * INTERVIEW_REPORT_OUTDATED with a message saying so, shown as it comes.
 */

import { useMemo } from 'react';
import { INTERVIEW_PATH, OBSERVE_PATH } from '../config.js';
import LectureHeader from '../lecture/LectureHeader.jsx';
import ResultsQuestions from './ResultsQuestions.jsx';
import ResultsSummary from './ResultsSummary.jsx';
import { reportMarkdownUrl } from './interviewApi.js';
import { HEADER, LAMP, STEPS, TEXT } from './interviewContent.js';
import { stepFor } from './interviewState.js';
import { buildResultsView } from './resultsView.js';

const T = TEXT.results;

export function Verdict({ view }) {
  return (
    <h1 className="tk-cd lc-h1 lc-verdict iv-verdict">
      {view.headline.lead} <span className="lc-red lc-verdict-accent">{view.headline.accent}</span>
    </h1>
  );
}

export function Counts({ view }) {
  return (
    <dl className="lc-stats">
      <div><dt className="tk-mono">Answered</dt><dd className="tk-cd">{view.counts.answered}</dd></div>
      <div><dt className="tk-mono">Skipped</dt><dd className="tk-cd">{view.counts.skipped}</dd></div>
      <div className="lc-stats-ink"><dt className="tk-mono">Hints used</dt><dd className="tk-cd">{view.counts.hints}</dd></div>
    </dl>
  );
}

export default function ResultsScreen({ interview, report, error }) {
  const view = useMemo(() => buildResultsView(report, { observePath: OBSERVE_PATH }), [report]);
  // A new tab: the print view is its own page; printing it leaves this one as it is.
  const openPrint = () => window.open(`${INTERVIEW_PATH}?id=${encodeURIComponent(interview.id)}&print=1`, '_blank', 'noopener');

  return (
    <>
      <LectureHeader text={HEADER} steps={STEPS} step={stepFor('scored')} lamp={LAMP.scored} />
      <div className="lc-body">
        <main className="lc-main lc-report">
          {error && <p className="lc-alert" role="alert">{error}</p>}
          {view.outdated ? (
            !error && <p className="lc-alert" role="alert">This report was made by another version of Vaani and cannot be shown here.</p>
          ) : (
            <>
              <span className="tk-mono lc-meta">{view.lectures.join(' · ')} · {view.endedBy}</span>
              <div className="lc-verdict-row">
                <div>
                  <Verdict view={view} />
                  <p className="tk-mono lc-meta">{view.counts.counted}{view.counts.rest && ` · ${view.counts.rest}`}</p>
                </div>
                <Counts view={view} />
              </div>
              <div className="lc-downloads">
                <a className="tk-mono tk-ghost lc-btn" href={reportMarkdownUrl(interview.id)} download>{T.markdown}</a>
                <button type="button" className="tk-mono tk-ghost lc-btn" onClick={openPrint}>{T.pdf}</button>
              </div>
              {view.notice && <p className="tk-mono lc-note">Planning: {view.notice}.</p>}
              {view.corrections.length > 0 && <p className="tk-mono lc-note">Scoring corrections: {view.corrections.join(' · ')}</p>}
              <ResultsSummary view={view} />
              <ResultsQuestions questions={view.questions} />
            </>
          )}
        </main>
      </div>
    </>
  );
}
