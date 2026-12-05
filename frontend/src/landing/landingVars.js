/**
 * landingVars.js -- the landing page's colours and timings as CSS variables.
 *
 * Moved out of LandingPage.jsx so node can test it (landingVars.test.js).
 * `ink` picks the palette: PALETTE (paper, landingContent.js) or PALETTE_INK
 * (below, the app's dark theme). Each entry becomes a variable:
 * paperDeep -> --lp-paper-deep. The stylesheets use only these variables, so flipping the palette recolours
 * the whole page in one render.
 */

import { CURSOR_HOTSPOT, HERO, IMAGES, PALETTE, PRELOADER, TAPE } from './landingContent.js';

/** Ink mode (data-theme="dark", the same switch and saved setting as /talk):
 *  the page's paper turns dark and its text light; the always-dark pieces
 *  keep their light-on-dark pair (bandPaper, bandInk) and sit a shade
 *  darker than the page, like /talk's tape box (talkContent.js INK). */
export const PALETTE_INK = {
  ...PALETTE,
  paper: '#141312',
  paperDeep: '#1F1D1A',
  ink: '#EEE9DF',
  tape: '#0B0A09',
  redText: '#FF3B1C',    // on a dark page the bright red passes (about 5.2:1)
  muted: '#A39D92',
  faint: '#6E685F',
  rule: '#34302B',
  bandInk: '#0B0A09',
};

const kebab = (s) => s.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

export function landingVars(ink) {
  const palette = ink ? PALETTE_INK : PALETTE;
  return {
    ...Object.fromEntries(Object.entries(palette).map(([k, v]) => [`--lp-${kebab(k)}`, v])),
    // The scissors cursor over the tape: image, hotspot, then a fallback.
    '--lp-cursor': `url("${IMAGES.cursor}") ${CURSOR_HOTSPOT.x} ${CURSOR_HOTSPOT.y}, crosshair`,
    '--lp-letter-step': `${HERO.letterStepS}s`,
    '--lp-tape-h': `${TAPE.heightPx}px`,
    '--lp-pre-delay': `${PRELOADER.liftStartS}s`,
    '--lp-pre-lift': `${PRELOADER.liftS}s`,
  };
}
