/**
 * TapeLabel -- the cassette on the plan form (LectureForm.jsx) whose label
 * writes itself as the teacher types: the title just under the picture's
 * orange band, "subject · audience · date" under it.
 *
 * Both lines are 68% of the label wide (lectureScreens.css) and stay on one
 * line. Each is sized to fit that width: fitLabelText (tapeLabel.js) picks
 * the font size from two numbers measured here; past its smallest size the
 * CSS ends the line in "...".
 *
 * How the measuring works. Each text is also drawn a second time in a hidden
 * span, on one line, at its start size: that span's width is "how wide the
 * text would be at full size". With the visible line's width, that is all
 * fitLabelText needs. Measuring happens in useLayoutEffect: React runs it
 * after it has put the new text into the page but BEFORE the browser paints,
 * so the teacher never sees a frame at the wrong size. It runs again when:
 *   - the text changes (the effect's dependency);
 *   - the line changes width, e.g. the window is resized and the aside
 *     narrows (a ResizeObserver: the browser calls us back when an
 *     element's size changes; disconnected on cleanup so it stops calling a
 *     label that is gone);
 *   - the web fonts finish loading (document.fonts.ready): until then the
 *     hidden span is measured in a fallback font of another width.
 */

import { useLayoutEffect, useRef, useState } from 'react';
import {
  TAPE_META_MAX_PX, TAPE_META_MIN_PX, TAPE_TITLE_MAX_PX, TAPE_TITLE_MIN_PX,
} from '../config.js';
import cassetteUrl from '../assets/lecture/cassette.webp';
import { TEXT } from './lectureContent.js';
import { fitLabelText } from './tapeLabel.js';

const TITLE = { maxSize: TAPE_TITLE_MAX_PX, minSize: TAPE_TITLE_MIN_PX };
const META = { maxSize: TAPE_META_MAX_PX, minSize: TAPE_META_MIN_PX };

/** Font size for `text` in the element `line`, measured from `probe`. */
function useFitText(line, probe, text, sizes) {
  const [size, setSize] = useState(sizes.maxSize);
  useLayoutEffect(() => {
    const measure = () => setSize(fitLabelText({
      // offsetWidth is a whole number of px and may be rounded down; +1 so a
      // text that "just fits" is never really half a pixel too wide.
      // offsetWidth/clientWidth ignore the -2deg rotation (they are layout
      // sizes, before transforms), which is what we want.
      textWidth: probe.current.offsetWidth + 1,
      boxWidth: line.current.clientWidth,
      ...sizes,
    }));
    measure();
    const watcher = new ResizeObserver(measure);
    watcher.observe(line.current);
    // The promise cannot be cancelled; `live` stops it measuring a label
    // that has already been cleaned up.
    let live = true;
    document.fonts.ready.then(() => { if (live) measure(); });
    return () => { live = false; watcher.disconnect(); };
  }, [line, probe, text, sizes]);
  return size;
}

export default function TapeLabel({ form }) {
  const day = form.start ? new Date(form.start).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : '';
  const meta = [form.subject, form.audience, day].filter((x) => x.trim()).join(' · ');
  const title = form.title.trim() || TEXT.form.untitled;

  const titleLine = useRef(null);
  const titleProbe = useRef(null);
  const metaLine = useRef(null);
  const metaProbe = useRef(null);
  const titleSize = useFitText(titleLine, titleProbe, title, TITLE);
  const metaSize = useFitText(metaLine, metaProbe, meta, META);

  return (
    <div className="lc-label-tape" aria-hidden="true">
      <img src={cassetteUrl} alt="" />
      <span ref={titleLine} className="tk-cd lc-label-title" style={{ fontSize: titleSize }}>{title}</span>
      <span ref={metaLine} className="tk-mono lc-label-meta" style={{ fontSize: metaSize }}>{meta}</span>
      {/* The hidden measuring copies, one line each, at the start size. */}
      <span className="lc-label-probes">
        <span ref={titleProbe} className="tk-cd lc-label-probe" style={{ fontSize: TAPE_TITLE_MAX_PX }}>{title}</span>
        <span ref={metaProbe} className="tk-mono lc-label-probe" style={{ fontSize: TAPE_META_MAX_PX }}>{meta}</span>
      </span>
    </div>
  );
}
