/**
 * ThemeToggle -- the landing header's Paper / Ink switch.
 *
 * The same switch and saved setting as /talk and /login: useInkMode
 * (talk/useInkMode.js) flips data-theme on <html> and saves it under
 * "vaani-theme" (theme/theme.js). A real <button> with an aria-label that
 * names what a click does, a 44 px round target, and the page's focus ring.
 */

import { Moon, Sun } from 'lucide-react';
import { THEME_TOGGLE } from './landingContent.js';

export default function ThemeToggle({ ink, onToggle }) {
  const label = ink ? THEME_TOGGLE.paper : THEME_TOGGLE.ink;
  const Icon = ink ? Sun : Moon;
  return (
    <button type="button" className="lp-theme" aria-label={label} title={label} onClick={onToggle}>
      <Icon size={THEME_TOGGLE.iconPx} strokeWidth={1.8} aria-hidden="true" />
    </button>
  );
}
