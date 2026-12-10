/**
 * InterviewPage (/interview) -- the mock interview (INTERVIEW API v0.1,
 * docs/contracts.md section 7), in the "On Air" shell that /talk, /observe
 * and /history use. ONE route; the query string picks the screen, so a
 * reload keeps you where you were:
 *   /interview                 set one up: pick lectures, then settings
 *                              (SetupScreen.jsx)
 *   /interview?id=<id>         one interview, drawn by its state
 *                              (InterviewDetail.jsx): planning, planned,
 *                              scoring, the results...
 *   /interview?id=<id>&print=1 its report as a plain document for
 *                              "Download (PDF)" (InterviewPrint.jsx): no shell
 * The class "lc" gives these screens Observe's type, rows, chips and
 * buttons (src/lecture/*.css); interview.css adds only what is new.
 *
 * The live session (the interviewer speaking, SHARED PROTOCOL v0.14) is not
 * built yet. It will be its own screen inside InterviewDetail, so this file
 * and the setup and results screens will not change for it.
 */

import { useSearchParams } from 'react-router-dom';
import OnAirShell from '../talk/OnAirShell.jsx';
import useInkMode from '../talk/useInkMode.js';
import InterviewDetail from './InterviewDetail.jsx';
import InterviewPrint from './InterviewPrint.jsx';
import SetupScreen from './SetupScreen.jsx';
import '../lecture/lecture.css';
import '../lecture/lectureScreens.css';
import '../lecture/lectureReport.css';
import './interview.css';
import './clipboard.css';

export default function InterviewPage() {
  const [params, setParams] = useSearchParams();
  const id = params.get('id');
  const { ink, toggleInk, style } = useInkMode();

  // After every hook (React needs the same hooks in the same order on every
  // render): the print view has no shell, it is a document to print.
  if (id && params.get('print')) return <InterviewPrint id={id} />;

  return (
    <OnAirShell ink={ink} onToggleInk={toggleInk} style={style} className="lc iv">
      <div className="lc-screen">
        {/* key: a new id is a new interview, with its own loading and polling. */}
        {id
          ? <InterviewDetail key={id} id={id} onNew={() => setParams({})} />
          : <SetupScreen onCreated={(newId) => setParams({ id: newId })} />}
      </div>
    </OnAirShell>
  );
}
