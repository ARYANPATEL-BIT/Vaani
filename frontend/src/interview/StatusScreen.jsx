/**
 * StatusScreen -- the in-between screens of one interview: planning,
 * plan failed, scoring and score failed. A big title, one line, and when the
 * server said why something failed (`said`, its `error` field), that text
 * word for word in the same red-edged box as Observe's FailedScreen.
 * `children`: the way on (New interview, Score again).
 * The title sits in a polite live region (a <div role="status"> around the
 * <h1>), so a screen reader hears "Scoring" turn into the next screen's
 * title without a jump in focus. The role is on the wrapper, not the <h1>:
 * a role on the <h1> replaces its heading role, and the page then had no
 * heading for a screen reader to find.
 */

import LectureHeader from '../lecture/LectureHeader.jsx';
import { HEADER, STEPS, TEXT } from './interviewContent.js';
import { stepFor } from './interviewState.js';

export default function StatusScreen({ screen, lamp, title, line, meta, said, error, children }) {
  return (
    <>
      <LectureHeader text={HEADER} steps={STEPS} step={stepFor(screen)} lamp={lamp} />
      <div className="lc-body">
        <main className="lc-main">
          <div role="status">
            <h1 className="tk-cd lc-h1 lc-h1-md">{title}<span className="tk-dot">.</span></h1>
          </div>
          {line && <p className="iv-lede">{line}</p>}
          {meta && <p className="tk-mono lc-meta">{meta}</p>}
          {said && (
            <section className="lc-said" role="alert">
              <span className="tk-mono lc-said-label">{TEXT.planFailed.said}</span>
              <p>{said}</p>
            </section>
          )}
          {error && <p className="lc-alert" role="alert">{error}</p>}
          {children && <div className="lc-buttons lc-buttons-left">{children}</div>}
        </main>
      </div>
    </>
  );
}
