/**
 * ClipArt -- the clipboard's clip, in two SVG pictures that sit on the
 * board in two different layers (docs/design/interview-clipboard/README.md):
 *
 *   ClipPlate  the red base plate, BELOW the paper. Riveted to the board:
 *              it never moves.
 *   ClipWire   the steel wire, the red top roll and the thumb tab, ABOVE
 *              the paper. It swings up on its hinge while a card arrives
 *              (`up`); clipboard.css turns the swing into a transition.
 *
 * Both use the same coordinates (viewBox, centre C), so laid on the same
 * spot they line up: the wire's front bar runs along the plate's front
 * edge. Both are decoration: aria-hidden, the list says everything.
 * Colours are literals: the clip is the same in light and dark mode.
 */

import { useId } from 'react';

const C = 106; // the centre line
const VIEW = '0 -12 212 74';

// The plate's outline: straight top, slightly flared sides, rounded front corners.
const plate = (dy) => `M${C - 100} ${6 + dy} L${C + 100} ${6 + dy} L${C + 102} ${47 + dy} `
  + `Q${C + 102} ${52 + dy} ${C + 96} ${52 + dy} L${C - 96} ${52 + dy} Q${C - 102} ${52 + dy} ${C - 102} ${47 + dy} Z`;

// The wire: a rectangular loop the plate's width, open at the hinge (top),
// its front bar with a small dip in the middle for the thumb.
const WIRE = `M${C - 94} 6 L${C - 94} 43 Q${C - 94} 49 ${C - 88} 49 L${C - 30} 49 `
  + `Q${C - 14} 49 ${C - 8} 45 Q${C} 40 ${C + 8} 45 Q${C + 14} 49 ${C + 30} 49 `
  + `L${C + 88} 49 Q${C + 94} 49 ${C + 94} 43 L${C + 94} 6`;

function Grommet({ x }) {
  return (
    <g>
      <circle cx={x} cy="26" r="10" fill="#EEE9DF" />
      <circle cx={x} cy="26" r="7.5" fill="#141312" />
      <circle cx={x} cy="26" r="4.5" fill="#B8240A" />
    </g>
  );
}

export function ClipPlate() {
  const dots = useId(); // a pattern id unique on the page
  return (
    <svg className="iv-clip-art iv-plate" viewBox={VIEW} aria-hidden="true" focusable="false">
      <defs>
        <pattern id={dots} width="4" height="4" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r="0.85" fill="#141312" />
        </pattern>
      </defs>
      <ellipse cx={C} cy="56" rx="104" ry="5" fill="#000" opacity="0.22" />
      <path d={plate(3)} fill="#B8240A" />
      <path d={plate(0)} fill="#FF3B1C" />
      <path d={plate(0)} fill={`url(#${dots})`} opacity="0.14" />
      <path d={`M${C - 100} 47 Q${C} 53 ${C + 100} 47`} fill="none" stroke="#EEE9DF" strokeWidth="1.4" opacity="0.6" />
      <Grommet x={C - 60} />
      <Grommet x={C + 60} />
    </svg>
  );
}

export function ClipWire({ up }) {
  return (
    <svg className={`iv-clip-art iv-wire${up ? ' is-up' : ''}`} viewBox={VIEW} aria-hidden="true" focusable="false">
      {/* The soft gap shadow under the raised front bar. */}
      <ellipse className="iv-wire-gap" cx={C} cy="54" rx="90" ry="3" fill="#000" />
      <g className="iv-wire-frame">
        <path d={WIRE} fill="none" stroke="#141312" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" />
        <path d={WIRE} fill="none" stroke="#A39D92" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
        <path d={`M${C - 92.5} 10 L${C - 92.5} 42 M${C - 86} 47.5 L${C - 32} 47.5`} fill="none" stroke="#EEE9DF" strokeWidth="1.2" opacity="0.8" />
      </g>
      {/* The top roll: the hinge the wire swings on. */}
      <rect x={C - 96} y="-2" width="192" height="12" rx="6" fill="#B8240A" />
      <rect x={C - 96} y="-4" width="192" height="11" rx="5.5" fill="#FF3B1C" />
      <path d={`M${C - 90} -0.5 L${C + 90} -0.5`} stroke="#EEE9DF" strokeWidth="1.6" opacity="0.8" />
      <g className="iv-wire-tab">
        <rect x={C - 18} y="-9" width="36" height="8" rx="4" fill="#141312" />
        <rect x={C - 14} y="-8" width="28" height="2" rx="1" fill="#4A453F" />
      </g>
    </svg>
  );
}

/** The phone tray's small clip: the plate and a closed wire, 40 x 14. */
export function ClipMini() {
  return (
    <svg className="iv-clip-mini" viewBox={`${C - 104} -6 208 62`} aria-hidden="true" focusable="false">
      <path d={plate(0)} fill="#FF3B1C" />
      <path d={WIRE} fill="none" stroke="#141312" strokeWidth="9" strokeLinecap="round" strokeLinejoin="round" />
      <path d={WIRE} fill="none" stroke="#A39D92" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      <rect x={C - 96} y="-4" width="192" height="11" rx="5.5" fill="#FF3B1C" />
    </svg>
  );
}
