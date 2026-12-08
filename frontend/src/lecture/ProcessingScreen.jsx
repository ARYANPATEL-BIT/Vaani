/**
 * ProcessingScreen -- the "Processing" step: the deck rewinding, how many
 * chunks are transcribed (GET /api/lectures/{id} chunks: queued, done,
 * failed), one square per chunk, and the transcript so far.
 *
 * The transcript box shows only what GET /transcript returned (it grows as
 * chunks finish); with nothing yet, the box is left out. LectureDetail.jsx
 * asks for both every LECTURE_POLL_MS.
 *
 * After a live recording the server waits for "which topics did you
 * complete?" (LECTURE API v0.9): while lecture.completion is 'waiting', the
 * CompletionCard sits on top, and the analysis starts once it is answered,
 * skipped, or the countdown ends (the server's own timeout).
 */

import { LECTURE_POLL_MS } from '../config.js';
import { CompletionCard } from './CompletionChecklist.jsx';
import Deck from './Deck.jsx';
import LectureHeader from './LectureHeader.jsx';
import PlanAside from './PlanAside.jsx';
import { isWaiting } from './completion.js';
import { LAMP, TEXT } from './lectureContent.js';
import { formatTimestamp } from './timeFormat.js';

const T = TEXT.processing;
const SO_FAR = 6; // the newest transcript lines shown

export default function ProcessingScreen({ lecture, segments, error, onAnswered }) {
  const { queued, done, failed } = lecture.chunks;
  const total = queued + done + failed;
  const pollS = LECTURE_POLL_MS / 1000;
  const pad3 = (n) => String(n).padStart(3, '0');
  // One square per chunk: done, then failed, then the one in work (blinking), then waiting.
  const squares = [
    ...Array(done).fill('done'), ...Array(failed).fill('failed'),
    ...(queued > 0 ? ['now'] : []), ...Array(Math.max(0, queued - 1)).fill('wait'),
  ];
  const recent = segments.slice(-SO_FAR);

  return (
    <>
      <LectureHeader step={2} lamp={{ ...LAMP.processing, text: `${LAMP.processing.text} · ${pollS} s` }} />
      <div className="lc-body">
        <main className="lc-main">
          <div className="lc-stage-row">
            <div>
              <h1 className="tk-cd lc-h1">{T.title}<span className="tk-dot">.</span></h1>
              <p className="tk-mono lc-chunk-line" aria-live="polite">{T.line(done, total, failed)}</p>
              <p className="tk-mono lc-meta">{T.hint(pollS)}</p>
            </div>
            <Deck state="rew" counter={`${pad3(done)}/${pad3(total)}`} label="Tape deck, rewinding" className="lc-deck-side-size" />
          </div>
          {error && <p className="lc-alert" role="alert">{error}</p>}
          {isWaiting(lecture) && <CompletionCard lecture={lecture} onAnswered={onAnswered} />}
          <div className="lc-squares" aria-hidden="true">
            {squares.map((s, i) => <span key={i} className={`lc-sq lc-sq-${s}`} />)}
          </div>
          {recent.length > 0 && (
            <section className="lc-tapebox lc-sofar" aria-label={T.soFar}>
              <div className="tk-mono lc-tapebox-head">
                <span className="lc-tapebox-title">{T.soFar}</span>
                <span>{T.grows}</span>
              </div>
              <ol>
                {recent.map((s) => (
                  // Keyed by segment id: only a line that is new rises in.
                  <li key={s.id} className="lc-rise">
                    <span className="tk-mono lc-seg-time">{formatTimestamp(s.start_ms)}</span>
                    <span>{s.text}</span>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </main>
        <PlanAside topics={lecture.topics} note={TEXT.aside.processing} />
      </div>
    </>
  );
}
