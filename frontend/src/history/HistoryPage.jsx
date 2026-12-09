/**
 * HistoryPage (/history) -- my past conversations and lectures, in the same
 * "On Air" shell as /talk and /observe (the rail's History icon opens it).
 * ONE route; the query string picks the screen, so a reload keeps it:
 *   /history                     the lists, Conversations tab (HistoryLists.jsx)
 *   /history?tab=lectures        the lists, Lectures tab
 *   /history?tab=interviews      the lists, Interviews tab (hidden on dev
 *                                for now: opens Conversations)
 *   /history?conversation=<id>   one conversation as a chat (ConversationView.jsx)
 *   /history?lecture=<id>        one lecture: its report with both downloads,
 *                                exactly as /observe shows it (LectureDetail.jsx)
 *   /history?interview=<id>      one mock interview, exactly as /interview
 *                                shows it (InterviewDetail.jsx)
 * The API is docs/contracts.md section 6 (conversations) and section 5
 * (lectures) and section 7 (interviews). The shell's class "lc" gives these screens the Observe
 * screens' type, rows, chips and buttons (src/lecture/*.css).
 */

import { Suspense, lazy } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { INTERVIEW_PATH, OBSERVE_PATH } from '../config.js';
import LectureDetail from '../lecture/LectureDetail.jsx';
import OnAirShell from '../talk/OnAirShell.jsx';
import useInkMode from '../talk/useInkMode.js';
import ConversationView from './ConversationView.jsx';
import HistoryLists from './HistoryLists.jsx';
import { TABS } from './historyView.js';
import '../lecture/lecture.css';
import '../lecture/lectureScreens.css';
import '../lecture/lectureReport.css';
import '../lecture/lectureMotion.css';
import './history.css';

// Loaded only when an interview is opened from history: the interview code
// is its own chunk (router.jsx), so the history page does not carry it.
// Its stylesheet comes with it (InterviewDetail.jsx imports interview.css).
const InterviewDetail = lazy(() => import('../interview/InterviewDetail.jsx'));

export default function HistoryPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const { ink, toggleInk, style } = useInkMode();
  const conversation = params.get('conversation');
  const lecture = params.get('lecture');
  const interview = params.get('interview');
  // Only a tab that is shown (TABS): an old ?tab=interviews link, while that
  // tab is hidden, opens Conversations instead of an empty, broken list.
  const tab = TABS.some((t) => t.id === params.get('tab')) ? params.get('tab') : 'conversations';
  const toList = (to = tab) => setParams(to === 'conversations' ? {} : { tab: to });

  let screen;
  if (lecture) {
    screen = (
      <>
        <button type="button" className="tk-mono lc-text-btn hs-back" onClick={() => toList('lectures')}>← Back to history</button>
        {/* key: a new id is a new lecture, with its own loading and polling. */}
        <LectureDetail key={lecture} id={lecture} onBack={() => toList('lectures')}
          onNew={() => navigate(`${OBSERVE_PATH}?new=1`)} />
      </>
    );
  } else if (interview) {
    screen = (
      <>
        <button type="button" className="tk-mono lc-text-btn hs-back" onClick={() => toList('interviews')}>← Back to history</button>
        <Suspense fallback={<p className="tk-mono lc-lede hs-back">Loading…</p>}>
          <InterviewDetail key={interview} id={interview} onNew={() => navigate(INTERVIEW_PATH)} />
        </Suspense>
      </>
    );
  } else if (conversation) {
    screen = <ConversationView key={conversation} id={conversation} onBack={() => toList('conversations')} />;
  } else {
    screen = (
      <HistoryLists key={tab} tab={tab} onTab={toList}
        onOpenConversation={(id) => setParams({ conversation: id })}
        onOpenLecture={(id) => setParams({ lecture: id })}
        onOpenInterview={(id) => setParams({ interview: id })} />
    );
  }
  return (
    <OnAirShell ink={ink} onToggleInk={toggleInk} style={style} className="lc hs iv">
      <div className="lc-screen">{screen}</div>
    </OnAirShell>
  );
}
