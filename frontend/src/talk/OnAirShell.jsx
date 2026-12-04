/**
 * OnAirShell -- the frame every On Air page sits in: the paper (or ink)
 * background with its film grain, the 72 px icon rail on the left, and one
 * column on the right that the page fills (its header, body and footer).
 * At phone width the rail is hidden and PhoneNav.jsx, a bar under the
 * column, takes its place (CSS decides which one shows).
 *
 * Used by /talk (StudioPage.jsx) and /lecture (LecturePage.jsx), so both
 * pages have the same rail, the same colours and the same dark mode.
 * `className` adds the page's own class next to "tk" (for example "lc").
 */

import PhoneNav from './PhoneNav.jsx';
import RailNav from './RailNav.jsx';
import './studio.css';

export default function OnAirShell({ ink, onToggleInk, style, className = '', children }) {
  return (
    <div className={`tk ${className}`} style={style}>
      <svg className="tk-grain" aria-hidden="true">
        <filter id="tk-grain-f"><feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" stitchTiles="stitch" /></filter>
        <rect width="100%" height="100%" filter="url(#tk-grain-f)" />
      </svg>
      <RailNav ink={ink} onToggleInk={onToggleInk} />
      <div className="tk-col">{children}</div>
      <PhoneNav />
    </div>
  );
}
