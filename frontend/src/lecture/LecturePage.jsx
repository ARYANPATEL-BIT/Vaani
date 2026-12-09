/**
 * LecturePage (/observe) -- lecture mode, called "Observe" on screen, in the "On Air" design: the same
 * shell as /talk (OnAirShell.jsx: icon rail, paper or ink, grain), with the
 * lecture screens inside. ONE route; which screen shows is decided by the
 * address bar's query string, so a reload keeps you where you were:
 *   /observe          my lectures (LectureList.jsx)
 *   /observe?new=1    the plan form (LectureForm.jsx)
 *   /observe?id=<id>  one lecture: audio, processing, failed or report
 *                     (LectureDetail.jsx)
 *   /observe?id=<id>&print=notes | review
 *                     its study notes or its educator review as a plain
 *                     document for printing or saving as a PDF
 *                     (PrintReport.jsx, printView.js): no shell, no rail.
 *                     The old &print=1 opens the educator review.
 * Each screen draws its own header (LectureHeader.jsx), body and footer.
 * The API is docs/contracts.md section 5.
 *
 * The first time a user opens the list, the intro plays over it
 * (LectureIntro.jsx; the rules are in introDecision.js, "seen" is kept by
 * introSeen.js). intro holds where that is:
 *   "play"     waiting for the intro's pictures
 *   "running"  the intro is on screen; the page under it does its arrival
 *   "fade"     reduced motion: the page only fades in
 *   "done"     finished: marked seen
 *   "none"     not shown (or skipped because a picture failed)
 */

import { useEffect, useState } from 'react';
import { useLoaderData, useSearchParams } from 'react-router-dom';
import { LECTURE_INTRO_FADE_MS, LECTURE_INTRO_MS } from '../config.js';
import useReducedMotion from '../landing/useReducedMotion.js';
import OnAirShell from '../talk/OnAirShell.jsx';
import useInkMode from '../talk/useInkMode.js';
import LectureDetail from './LectureDetail.jsx';
import LectureForm from './LectureForm.jsx';
import LectureIntro from './LectureIntro.jsx';
import LectureList from './LectureList.jsx';
import PrintReport from './PrintReport.jsx';
import { shouldPlayIntro } from './introDecision.js';
import { printKind } from './printView.js';
import { hasSeenIntro, markIntroSeen } from './introSeen.js';
import './lecture.css';
import './lectureScreens.css';
import './lectureReport.css';
import './lectureMotion.css';

export default function LecturePage() {
  const [params, setParams] = useSearchParams();
  const id = params.get('id');
  const isNew = !id && Boolean(params.get('new'));
  const isList = !id && !isNew;
  const toList = () => setParams({});
  const toNew = () => setParams({ new: '1' });

  // What this route's sign-in gate (router.jsx) returned: the user, or the
  // "no user" answer when sign-in is off. The page only draws once it ran.
  const me = useLoaderData();
  const { ink, toggleInk, style } = useInkMode();
  const reducedMotion = useReducedMotion();
  // Decided once, when the page opens: moving between screens later does not
  // start the intro halfway through a visit.
  const [intro, setIntro] = useState(() => shouldPlayIntro({
    signedIn: me !== undefined,
    search: params.toString(),
    seen: hasSeenIntro(me),
    reducedMotion,
  }));

  useEffect(() => {
    if (intro === 'done') markIntroSeen(me); // only once it has finished (rule 2)
  }, [intro, me]);

  useEffect(() => {
    if (intro !== 'fade') return undefined;
    const timer = setTimeout(() => setIntro('done'), LECTURE_INTRO_FADE_MS);
    return () => clearTimeout(timer); // page left mid-fade: nothing is marked
  }, [intro]);

  // The print view (after every hook: React needs the same hooks, in the
  // same order, on every render) has no shell: it is a document to print.
  if (id && params.get('print')) return <PrintReport id={id} kind={printKind(params.get('print'))} />;

  // The intro belongs to the list: opening a lecture or the form while it
  // plays removes it (its cleanup stops the timer, nothing is marked).
  const showIntro = isList && (intro === 'play' || intro === 'running');
  let arrive = '';
  if (isList && intro === 'running') arrive = ' ix-arrive';
  if (intro === 'fade') arrive = ' ix-reduced-arrive';

  return (
    <OnAirShell ink={ink} onToggleInk={toggleInk} style={style} className="lc">
      {/* setIntro is the state setter: React keeps it the same function on
          every render, so the intro's effect runs once, not on each render. */}
      {showIntro && <LectureIntro onPhase={setIntro} />}
      <div className={`lc-screen${arrive}`}
        style={{ '--intro-ms': `${LECTURE_INTRO_MS}ms`, '--fade-ms': `${LECTURE_INTRO_FADE_MS}ms` }}>
        {id && <LectureDetail key={id} id={id} onBack={toList} onNew={toNew} />}
        {isNew && <LectureForm onCreated={(newId) => setParams({ id: newId })} onCancel={toList} />}
        {isList && <LectureList onOpen={(openId) => setParams({ id: openId })} onNew={toNew} />}
      </div>
    </OnAirShell>
  );
}
