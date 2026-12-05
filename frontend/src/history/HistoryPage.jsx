/**
 * HistoryPage (/history) -- my past conversations and lectures, in the same
 * "On Air" shell as /talk and /observe (the rail's History icon opens it).
 * ONE route; the query string picks the screen, so a reload keeps it:
 *   /history                     the lists, Conversations tab (HistoryLists.jsx)
 *   /history?tab=lectures        the lists, Lectures tab
 *   /history?conversation=<id>   one conversation as a chat (ConversationView.jsx)
 *   /history?lecture=<id>        one lecture: its report with both downloads,
 *                                exactly as /observe shows it (LectureDetail.jsx)
 * The API is docs/contracts.md section 6 (conversations) and section 5
 * (lectures). The shell's class "lc" gives these screens the Observe
 * screens' type, rows, chips and buttons (src/lecture/*.css).
 */

import { useNavigate, useSearchParams } from 'react-router-dom';
import { OBSERVE_PATH } from '../config.js';
import LectureDetail from '../lecture/LectureDetail.jsx';
import OnAirShell from '../talk/OnAirShell.jsx';
import useInkMode from '../talk/useInkMode.js';
import ConversationView from './ConversationView.jsx';
import HistoryLists from './HistoryLists.jsx';
import '../lecture/lecture.css';
import '../lecture/lectureScreens.css';
import '../lecture/lectureReport.css';
import '../lecture/lectureMotion.css';
import './history.css';

export default function HistoryPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const { ink, toggleInk, style } = useInkMode();
  const conversation = params.get('conversation');
  const lecture = params.get('lecture');
  const tab = params.get('tab') === 'lectures' ? 'lectures' : 'conversations';
  const toList = (to = tab) => setParams(to === 'lectures' ? { tab: 'lectures' } : {});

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
  } else if (conversation) {
    screen = <ConversationView key={conversation} id={conversation} onBack={() => toList('conversations')} />;
  } else {
    screen = (
      <HistoryLists key={tab} tab={tab} onTab={toList}
        onOpenConversation={(id) => setParams({ conversation: id })}
        onOpenLecture={(id) => setParams({ lecture: id })} />
    );
  }
  return (
    <OnAirShell ink={ink} onToggleInk={toggleInk} style={style} className="lc hs">
      <div className="lc-screen">{screen}</div>
    </OnAirShell>
  );
}
