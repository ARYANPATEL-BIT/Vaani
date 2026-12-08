/**
 * RailNav -- the Studio's 72 px icon rail (desktop and tablet; hidden on a
 * phone, where the Ink toggle lives in the settings sheet instead).
 *
 * Shared by /talk and /observe (OnAirShell.jsx). Every item of the old
 * sidebar that is visible today is here: Talk (was "Conversation"),
 * Observe (lecture mode), Interview (src/interview/), History (src/history/), the theme toggle (here "Ink
 * mode") and the operator avatar. Sign out (feat/login-page) posts
 * /auth/logout and opens /login (src/login/useSignOut.js).
 */

import { Link, NavLink, useLoaderData } from 'react-router-dom';
import { CassetteTape, History, LogOut, MessageSquareText, Mic, Moon, Sun } from 'lucide-react';
import useSignOut from '../login/useSignOut.js';
import { operatorFor } from '../login/loginState.js';
import { TEXT } from './talkContent.js';
import { HISTORY_PATH, INTERVIEW_PATH, OBSERVE_PATH } from '../config.js';
import { VaaniIcon } from '../components/brand/VaaniLogo.jsx';

const ICON = 20; // px, lucide takes a number

export default function RailNav({ ink, onToggleInk }) {
  const inkLabel = ink ? TEXT.rail.paper : TEXT.rail.ink;
  const signOut = useSignOut();
  // The page's loader (the sign-in gate) said who is in; nobody when auth is off.
  const operator = operatorFor(useLoaderData());
  return (
    <nav className="tk-rail" aria-label={TEXT.rail.nav}>
      <Link to="/" className="tk-rail-mark" aria-label={TEXT.rail.home}>
        <VaaniIcon size={28} ink="var(--tk-text)" paper="var(--tk-bg)" />
      </Link>
      <div className="tk-rail-group">
        {/* NavLink adds aria-current="page" and the class "active" when its page is open. */}
        <NavLink to="/talk" className="tk-rail-btn" aria-label={TEXT.rail.talk} title={TEXT.rail.talk}>
          <Mic size={ICON} strokeWidth={1.8} aria-hidden="true" />
        </NavLink>
        {/* The lecture intro (LectureIntro.jsx) flies out of this icon. */}
        <NavLink to={OBSERVE_PATH} className="tk-rail-btn" aria-label={TEXT.rail.lecture} title={TEXT.rail.lecture}>
          <CassetteTape size={ICON} strokeWidth={1.8} aria-hidden="true" />
        </NavLink>
        <NavLink to={INTERVIEW_PATH} className="tk-rail-btn" aria-label={TEXT.rail.interview} title={TEXT.rail.interview}>
          <MessageSquareText size={ICON} strokeWidth={1.8} aria-hidden="true" />
        </NavLink>
        <NavLink to={HISTORY_PATH} className="tk-rail-btn" aria-label={TEXT.rail.history} title={TEXT.rail.history}>
          <History size={ICON} strokeWidth={1.8} aria-hidden="true" />
        </NavLink>
      </div>
      <div className="tk-rail-group tk-rail-foot">
        {/* The label names what a click does, like the old sidebar toggle. */}
        <button type="button" className="tk-rail-btn" aria-label={inkLabel} title={inkLabel} onClick={onToggleInk}>
          {ink
            ? <Sun size={ICON} strokeWidth={1.8} aria-hidden="true" />
            : <Moon size={ICON} strokeWidth={1.8} aria-hidden="true" />}
        </button>
        {operator.signedIn && (
          <button type="button" className="tk-rail-btn" aria-label={TEXT.rail.signOut} title={TEXT.rail.signOut} onClick={signOut}>
            <LogOut size={ICON} strokeWidth={1.8} aria-hidden="true" />
          </button>
        )}
        <span className="tk-mono tk-avatar" role="img" aria-label={operator.name} title={operator.name}>{operator.initial}</span>
      </div>
    </nav>
  );
}
