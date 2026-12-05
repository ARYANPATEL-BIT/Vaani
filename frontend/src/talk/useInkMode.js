/**
 * useInkMode -- the On Air pages' light/dark switch ("Paper" and "Ink").
 *
 * Moved here from StudioPage.jsx unchanged, so /talk and /lecture share it.
 * The app's dark theme is one attribute on <html> (data-theme, theme.js);
 * this hook reads it once, flips and saves it on toggle, and returns the
 * --tk-* CSS variables of the current palette (talkContent.js PAPER or INK).
 * The On Air stylesheets only use those variables, so one style object on
 * the page's root recolours everything under it.
 */

import { useCallback, useState } from 'react';
import { applyTheme, saveTheme } from '../theme/theme.js';
import { INK, PAPER, TAPE } from './talkContent.js';

// PAPER.bg -> --tk-bg, TAPE.colors.rule -> --tk-tape-rule, and so on.
const toVars = (obj, prefix) => Object.fromEntries(Object.entries(obj).map(([k, v]) => [`${prefix}${k}`, v]));
const TAPE_VARS = toVars(TAPE.colors, '--tk-tape-');
// Exported for /lecture's print view, which is always on paper.
export const vars = (palette) => ({ ...toVars(palette, '--tk-'), ...TAPE_VARS });

export default function useInkMode() {
  const [ink, setInk] = useState(() => document.documentElement.dataset.theme === 'dark');
  const toggleInk = useCallback(() => {
    const next = ink ? 'light' : 'dark';
    applyTheme(next, document.documentElement);
    saveTheme(next, () => window.localStorage);
    setInk(!ink);
  }, [ink]);
  return { ink, toggleInk, style: vars(ink ? INK : PAPER) };
}
