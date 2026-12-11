/**
 * InterviewDetail -- one interview, drawn by its state (docs/contracts.md
 * 7.1; the mapping is screenFor in interviewState.js):
 *   planning      "Planning", asking again every INTERVIEW_POLL_MS
 *   plan_failed   the server's error, and "New interview"
 *   planned       how many questions, the notice, Start and "End and
 *                 score" (PlannedScreen.jsx)
 *   (started)     after Start, in THIS tab: the live session
 *                 (SessionScreen.jsx); polling pauses meanwhile
 *   live          started elsewhere, or its socket closed: "In progress",
 *                 asking again every INTERVIEW_POLL_MS until it is scoring
 *   scoring       "Scoring", asking again every INTERVIEW_POLL_MS
 *   score_failed  the server's error, and "Score again"
 *   scored        the report (GET .../report) -> ResultsScreen.jsx
 * Used by /interview?id= and by /history?interview=.
 *
 * Polling is a chain of timeouts, as in LectureDetail.jsx: each answer
 * decides whether to ask again (pollAgain), and the effect's cleanup sets
 * `stop` so a late answer for a page already left changes nothing. While
 * the tab is hidden the chain pauses; it asks at once when the tab is
 * shown again (the visibilitychange event).
 */

import { useCallback, useEffect, useState } from 'react';
import { INTERVIEW_POLL_MS } from '../config.js';
import LectureHeader from '../lecture/LectureHeader.jsx';
import PlannedScreen from './PlannedScreen.jsx';
import ResultsScreen from './ResultsScreen.jsx';
import SessionScreen from './SessionScreen.jsx';
import StatusScreen from './StatusScreen.jsx';
import { endInterview, getInterview, getReport, scoreAgain } from './interviewApi.js';
import { HEADER, LAMP, STEPS, TEXT } from './interviewContent.js';
import { fetchInterview, pollAgain, screenFor, shouldPoll } from './interviewState.js';
// Here, not only in InterviewPage.jsx: /history opens this screen on its own.
import './interview.css';

export default function InterviewDetail({ id, onNew }) {
  const [interview, setInterview] = useState(null);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [retrying, setRetrying] = useState(false); // POST .../score is on its way
  const [started, setStarted] = useState(false); // the session runs in this tab
  const state = interview?.state;

  // One load (fetchInterview, interviewState.js). Returns the state the
  // server gave, or undefined when the interview could not be read: then the
  // last interview stays on screen with the error under it.
  const load = useCallback(async () => {
    const got = await fetchInterview(id, { getInterview, getReport });
    setError(got.error);
    if (!got.interview) return undefined;
    setInterview(got.interview);
    setReport(got.report);
    return got.interview.state;
  }, [id]);

  // First load, then every INTERVIEW_POLL_MS while the server is working.
  useEffect(() => {
    let stop = false;
    let timer;
    let paused = false; // a tick came due while the tab was hidden
    async function tick() {
      if (document.hidden) { paused = true; return; }
      const now = await load(); // undefined: this request failed
      // `state` is the last one this effect was started with: a failed
      // request while planning or scoring tries again (pollAgain).
      if (!stop && pollAgain(now, state)) timer = setTimeout(tick, INTERVIEW_POLL_MS);
    }
    // This effect also restarts whenever the state changes, and that change
    // came from an answer just received: so only the very first run asks at
    // once; a restart waits one interval (it used to ask again at once,
    // two GETs for every change).
    function onVisible() {
      if (!document.hidden && paused) { paused = false; tick(); }
    }
    document.addEventListener('visibilitychange', onVisible);
    if (state === undefined) tick();
    // While the session runs here, the socket says everything: no polling.
    else if (shouldPoll(state) && !started) timer = setTimeout(tick, INTERVIEW_POLL_MS);
    return () => {
      stop = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [load, state, started]);

  // The session is over (ended, or dropped and "See your results"): back to
  // the server's view of the interview, which is scoring by now.
  const sessionOver = useCallback(async () => {
    setStarted(false);
    await load();
  }, [load]);

  async function endHere() {
    setRetrying(true); // the same "a request is on its way" guard as retry
    const res = await endInterview(id);
    if (res.error) setError(res.error);
    else await load();
    setRetrying(false);
  }

  async function retry() {
    // Disabled at once, so a double click sends ONE request.
    setRetrying(true);
    const res = await scoreAgain(id);
    if (res.error) setError(res.error);
    else await load(); // now "scoring": the effect above starts polling again
    setRetrying(false);
  }

  if (!interview) {
    return (
      <>
        <LectureHeader text={HEADER} steps={STEPS} step={null} lamp={LAMP.pick} />
        <main className="lc-main">
          {error ? <p className="lc-alert" role="alert">{error}</p> : <p className="tk-mono lc-lede">{TEXT.loading}</p>}
        </main>
      </>
    );
  }

  const pollS = INTERVIEW_POLL_MS / 1000;
  if (started && (state === 'planned' || state === 'live')) {
    return <SessionScreen interview={interview} onEnded={sessionOver} />;
  }
  switch (screenFor(state)) {
    case 'planning':
      return <StatusScreen screen="planning" lamp={LAMP.planning} title={TEXT.planning.title}
        line={TEXT.planning.line} meta={TEXT.planning.poll(pollS)} error={error} />;
    case 'plan_failed':
      return (
        <StatusScreen screen="plan_failed" lamp={LAMP.failed} title={TEXT.planFailed.title}
          said={TEXT.planFailed.message} raw={interview.error} error={error}>
          <button type="button" className="tk-mono tk-big lc-btn" onClick={onNew}>{TEXT.planFailed.again}</button>
        </StatusScreen>
      );
    case 'planned':
      return <PlannedScreen interview={interview} onStart={() => setStarted(true)} onEnded={load} loadError={error} />;
    case 'live':
      return (
        <StatusScreen screen="live" lamp={LAMP.live} title={TEXT.live.title}
          line={TEXT.live.line} meta={TEXT.planning.poll(pollS)} error={error}>
          {/* POST .../end stops a live session from anywhere (contracts.md 7.2). */}
          <button type="button" className="tk-mono tk-ghost lc-btn" disabled={retrying} onClick={endHere}>{TEXT.planned.end}</button>
        </StatusScreen>
      );
    case 'scoring':
      return <StatusScreen screen="scoring" lamp={LAMP.scoring} title={TEXT.scoring.title}
        line={TEXT.scoring.line} meta={TEXT.planning.poll(pollS)} error={error} />;
    case 'score_failed':
      return (
        <StatusScreen screen="score_failed" lamp={LAMP.failed} title={TEXT.scoreFailed.title}
          said={TEXT.scoreFailed.message} raw={interview.error} error={error}>
          <button type="button" className="tk-mono tk-big lc-btn" disabled={retrying} onClick={retry}>{TEXT.scoreFailed.again}</button>
        </StatusScreen>
      );
    case 'scored':
      return <ResultsScreen interview={interview} report={report} error={error} />;
    default:
      return <StatusScreen screen="planning" lamp={LAMP.failed} title={TEXT.planFailed.title}
        said={TEXT.unknownState} raw={`unknown interview state: ${state}`} />;
  }
}
