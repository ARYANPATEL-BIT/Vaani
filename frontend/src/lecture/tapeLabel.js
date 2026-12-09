/**
 * tapeLabel.js -- how big the cassette label's text may be (TapeLabel.jsx).
 *
 * The label has two lines of text printed on the cassette picture: the title
 * and, under it, the meta (subject, audience, date). Each is one line, 68%
 * of the label wide, and must never run past that width.
 *
 * The rule: start at maxSize and shrink until the text fits on one line,
 * down to minSize. If it still does not fit at minSize, stay at minSize: the
 * CSS cuts the line and ends it in "..." (text-overflow: ellipsis).
 *
 * Text width grows in proportion to the font size (letter spacing in these
 * fonts is set in em, so it scales too). So ONE measurement at maxSize is
 * enough: at size s the text is textWidth * s / maxSize wide, and the
 * largest whole size that fits is floor(maxSize * boxWidth / textWidth).
 *
 * Pure: no React, no DOM. Tested by tapeLabel.test.js.
 */

/**
 * @param {object} p
 * @param {number} p.textWidth  the text's width on one line at maxSize, px
 * @param {number} p.boxWidth   the width it must fit in, px
 * @param {number} p.maxSize    the size to start from, px
 * @param {number} p.minSize    the smallest size; past it, "...", px
 * @returns {number} the font size, px
 */
export function fitLabelText({ textWidth, boxWidth, maxSize, minSize }) {
  // Nothing measured yet (empty text, or the box is not laid out): start size.
  if (textWidth <= 0 || boxWidth <= 0) return maxSize;
  const widest = Math.floor((maxSize * boxWidth) / textWidth);
  return Math.max(minSize, Math.min(maxSize, widest));
}
