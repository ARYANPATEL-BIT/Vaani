/**
 * PhoneNav -- the bottom bar of the On Air pages at phone width (767 px and
 * narrower), where the icon rail (RailNav.jsx) is hidden: Talk, Observe (lecture mode),
 * Interview and History, the same four places as the rail, each a 44 px or
 * larger target. Hidden above phone width by CSS (studioParts.css), so the
 * page never shows both.
 *
 * Only these four: the Ink toggle and sign-out stay where they already are
 * on a phone (the settings sheet on /talk).
 * The lecture intro (LectureIntro.jsx) flies out of this bar's Lecture icon
 * on a phone, as it flies out of the rail's on a wider screen.
 */

import { NavLink } from 'react-router-dom';
import { CassetteTape, History, MessageSquareText, Mic } from 'lucide-react';
import { TEXT } from './talkContent.js';
import { HISTORY_PATH, INTERVIEW_PATH, OBSERVE_PATH } from '../config.js';

const ICON = 20; // px, as in the rail

export default function PhoneNav() {
  return (
    <nav className="tk-phonenav" aria-label={TEXT.rail.nav}>
      {/* NavLink adds aria-current="page" and the class "active" on its own page. */}
      <NavLink to="/talk" className="tk-mono tk-phonenav-btn">
        <Mic size={ICON} strokeWidth={1.8} aria-hidden="true" />
        <span>{TEXT.rail.talk}</span>
      </NavLink>
      <NavLink to={OBSERVE_PATH} className="tk-mono tk-phonenav-btn">
        <CassetteTape size={ICON} strokeWidth={1.8} aria-hidden="true" />
        <span>{TEXT.rail.lecture}</span>
      </NavLink>
      <NavLink to={INTERVIEW_PATH} className="tk-mono tk-phonenav-btn">
        <MessageSquareText size={ICON} strokeWidth={1.8} aria-hidden="true" />
        <span>{TEXT.rail.interview}</span>
      </NavLink>
      <NavLink to={HISTORY_PATH} className="tk-mono tk-phonenav-btn" aria-label={TEXT.rail.history}>
        <History size={ICON} strokeWidth={1.8} aria-hidden="true" />
        <span>{TEXT.rail.historyShort}</span>
      </NavLink>
    </nav>
  );
}
