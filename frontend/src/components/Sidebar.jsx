/**
 * Sidebar — Left navigation rail with logo, nav items, theme toggle,
 * operator row & logout.
 *
 * Who is signed in comes from the sidebar layout's loader (the sign-in gate,
 * login/requireSignIn.js, wired in router.jsx): useLoaderData() returns what
 * that loader returned. With auth off on the server it is nobody: the row
 * says "Operator" and there is no Logout, since there is nothing to end.
 */

import { useState } from 'react';
import { NavLink, useLoaderData } from 'react-router-dom';
import {
  Mic, Video, History, User, BarChart2, Settings,
  ChevronRight, LogOut, AudioLines, Moon, Sun, CassetteTape, MessageSquareText
} from 'lucide-react';
import { applyTheme, saveTheme } from '../theme/theme.js';
import { HISTORY_PATH, INTERVIEW_PATH, OBSERVE_PATH } from '../config.js';
import { VaaniIcon, VaaniLogo } from './brand/VaaniLogo.jsx';
import { operatorFor } from '../login/loginState.js';
import useSignOut from '../login/useSignOut.js';
import './AppLayout.css';

// Width of the sidebar's icon column in px. Every row (nav and footer) uses
// it, and .operator-avatar in AppLayout.css matches it, so all the icons sit
// in one vertical line. lucide takes the size as a px number.
const ICON_SIZE = 20;

// hidden: true keeps an item out of the sidebar only. Its route and page
// still exist, so /loopback still opens when typed as a URL.
// Remove the flag to bring an item back.
const NAV_ITEMS = [
  { to: '/talk', label: 'Conversation', icon: Mic },
  { to: '/loopback', label: 'Studio', icon: Video, hidden: true },
  // Phase 2: enrol your own voice and generate speech in it (/voice).
  { to: '/voice', label: 'Voice studio', icon: AudioLines },
  // Lecture mode, "Observe" on screen: record or upload a lecture and get a report.
  { to: OBSERVE_PATH, label: 'Observe', icon: CassetteTape },
  // Mock interview on my own analysed lectures (src/interview/).
  { to: INTERVIEW_PATH, label: 'Interview', icon: MessageSquareText },
  // My past conversations and lectures (src/history/).
  { to: HISTORY_PATH, label: 'History', icon: History },
  { to: '/identity', label: 'Identity', icon: User, disabled: true, hidden: true },
  { to: '/spend', label: 'Spend & Quota', icon: BarChart2, disabled: true, hidden: true },
  { to: '/settings', label: 'Settings', icon: Settings, disabled: true, hidden: true },
];

const VISIBLE_NAV_ITEMS = NAV_ITEMS.filter((item) => !item.hidden);

export default function Sidebar() {
  // The inline script in index.html already chose the theme and set it on
  // <html> before React loaded, so start from what it chose.
  const [theme, setTheme] = useState(
    () => (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'),
  );

  function toggleTheme() {
    const next = theme === 'dark' ? 'light' : 'dark';
    applyTheme(next, document.documentElement); // CSS recolours everything
    saveTheme(next, () => window.localStorage); // remembered for next visit
    setTheme(next); // only this button's icon and label re-render
  }

  const toggleLabel = theme === 'dark' ? 'Light mode' : 'Dark mode';
  const operator = operatorFor(useLoaderData());
  const signOut = useSignOut();

  return (
    <aside className="sidebar">
      {/* Logo */}
      <NavLink to="/" className="sidebar-logo" aria-label="Vaani home">
        <span className="logo-wordmark">
          <VaaniLogo height={28} ink="var(--logo-ink)" paper="var(--logo-paper)" />
        </span>
        <span className="logo-icon">
          <VaaniIcon size={28} ink="var(--logo-ink)" paper="var(--logo-paper)" />
        </span>
      </NavLink>

      {/* Navigation */}
      <nav className="sidebar-nav" aria-label="Main navigation">
        {VISIBLE_NAV_ITEMS.map(({ to, label, icon: Icon, end, disabled }) =>
          disabled ? (
            <div key={label} className="nav-item" style={{ opacity: 0.45, cursor: 'default' }}>
              <Icon size={ICON_SIZE} strokeWidth={1.8} />
              <span>{label}</span>
            </div>
          ) : (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
            >
              <Icon size={ICON_SIZE} strokeWidth={1.8} />
              <span>{label}</span>
            </NavLink>
          )
        )}
      </nav>

      {/* Footer */}
      <div className="sidebar-footer">
        {/* The label names what a click does: "Dark mode" in light, "Light
            mode" in dark. No aria-pressed: a label that changes AND a pressed
            state would tell a screen reader two different things. aria-label
            and title repeat the text for the collapsed, icon-only rail. */}
        <button
          type="button"
          className="sidebar-theme-toggle"
          aria-label={toggleLabel}
          title={toggleLabel}
          onClick={toggleTheme}
        >
          {theme === 'dark'
            ? <Sun size={ICON_SIZE} strokeWidth={1.8} aria-hidden="true" />
            : <Moon size={ICON_SIZE} strokeWidth={1.8} aria-hidden="true" />}
          <span>{toggleLabel}</span>
        </button>
        <div className="operator-row" title={operator.name}>
          <div className="operator-avatar" aria-hidden="true">{operator.initial}</div>
          <span className="operator-name">{operator.name}</span>
          <ChevronRight className="operator-chevron" size={16} strokeWidth={2} color="var(--c-muted)" />
        </div>
        {operator.signedIn && (
          <button type="button" className="sidebar-logout" aria-label="Logout" title="Logout" onClick={signOut}>
            <LogOut size={ICON_SIZE} strokeWidth={1.8} aria-hidden="true" />
            <span>Logout</span>
          </button>
        )}
      </div>
    </aside>
  );
}
