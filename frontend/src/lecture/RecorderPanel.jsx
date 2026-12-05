/**
 * RecorderPanel -- the "Tape" step when recording in the browser: the big
 * timer, the deck (slow reels while recording), "Chunks sent x / y", the
 * live tape of chunk lamps, and the footer with the tape counter and
 * Start / End lecture.
 *
 * All the recording work is in useLectureRecorder.js; this only draws it.
 * Chunk lamps come from the queue's per-chunk states (chunkQueue.js): sent,
 * waiting (red, blinking) or refused, then one lamp filling up for the chunk
 * being recorded now. The strip shows the newest LAMPS chunks.
 *
 * Closing the tab while audio is being recorded or still waits to be sent
 * would lose it, so the browser is asked to warn first (beforeunload).
 *
 * While recording, the screen is kept on (wakeLock.js): a sleeping screen
 * can pause the page and its recording. Where the browser cannot do that,
 * the panel says "Keep this screen on" instead.
 */

import { useEffect } from 'react';
import { LECTURE_CHUNK_MS } from '../config.js';
import { isWakeLockSupported, keepAwake } from './wakeLock.js';
import Deck from './Deck.jsx';
import LectureHeader from './LectureHeader.jsx';
import PlanAside, { SourceToggle } from './PlanAside.jsx';
import { LAMP, TEXT } from './lectureContent.js';
import { formatClock, formatHourMinute as hm } from './timeFormat.js';
import { useLectureRecorder } from './useLectureRecorder.js';

const T = TEXT.rec;
const LAMPS = 18;      // lamps in the live tape, the one being recorded included
const LABEL_EVERY = 3; // a time label under every third lamp

/** 522 s -> "00:08:42": the footer's tape counter, always with hours. */
const counter = (s) => {
  const t = Math.floor(s);
  return [Math.floor(t / 3600), Math.floor((t % 3600) / 60), t % 60].map((n) => String(n).padStart(2, '0')).join(':');
};

function ChunkLamps({ stats, seconds, live }) {
  const chunkS = LECTURE_CHUNK_MS / 1000;
  const first = Math.max(0, stats.states.length - (LAMPS - 1));
  const shown = stats.states.slice(first);
  const fill = ((seconds % chunkS) / chunkS) * 100; // how far the current chunk is
  const cells = [...shown.map((st, i) => ({ key: first + i, st }))];
  if (live) cells.push({ key: 'now', st: 'now' });
  while (cells.length < LAMPS) cells.push({ key: `e${cells.length}`, st: 'empty' });
  return (
    <section className="lc-tapebox lc-chunks tk-wide-only" aria-label={T.liveTape(chunkS)}>
      <div className="tk-mono lc-tapebox-head">
        <span className="lc-tapebox-title"><span className="lc-ring" aria-hidden="true" />{T.liveTape(chunkS)}</span>
        <span aria-hidden="true">{T.legend[0]} · <span className="lc-red">{T.legend[1]}</span> · {T.legend[2]}</span>
      </div>
      <div className="lc-lamps" aria-hidden="true">
        {cells.map((c) => (
          <span key={c.key} className={`lc-lamp-cell lc-cell-${c.st}`}>
            {c.st === 'now' && <span className="lc-cell-fill" style={{ width: `${fill}%` }} />}
          </span>
        ))}
      </div>
      <div className="tk-mono lc-lamp-ticks" aria-hidden="true">
        {Array.from({ length: LAMPS / LABEL_EVERY }, (_, i) => (
          <span key={i}>{formatClock((first + i * LABEL_EVERY) * chunkS)}</span>
        ))}
      </div>
    </section>
  );
}

export default function RecorderPanel({ lecture, source, onSource, onFinished }) {
  const { state, seconds, stats, error, retryIn, start, end } = useLectureRecorder(lecture.id, onFinished);
  const live = state === 'recording' || state === 'ending' || (state === 'error' && stats.total > 0);

  // The browser shows its own "leave site?" box when a beforeunload handler
  // calls preventDefault. The text of the box cannot be changed.
  useEffect(() => {
    if (!live) return undefined;
    const warn = (e) => { e.preventDefault(); };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [live]);

  // The wake lock, held only while recording; keepAwake takes it again when
  // the tab comes back into view (the browser drops it when hidden).
  const recordingNow = state === 'recording';
  const canKeepAwake = isWakeLockSupported(navigator);
  useEffect(() => {
    if (!recordingNow || !canKeepAwake) return undefined;
    const lock = keepAwake(navigator, document);
    return () => lock.stop();
  }, [recordingNow, canKeepAwake]);

  const [mm, ss] = formatClock(seconds).split(':').slice(-2);
  const hours = seconds >= 3600 ? `${Math.floor(seconds / 3600)}:` : '';
  const recording = state === 'recording';
  const lamp = live ? { ...LAMP.rec, text: `${LAMP.rec.text} · ${counter(seconds)}` } : LAMP.offAir;

  return (
    <>
      <LectureHeader step={1} lamp={lamp} />
      <div className="lc-body">
        <main className={`lc-main lc-rec-main${live ? ' lc-live' : ''}`}>
          <div className="lc-bar-row">
            <SourceToggle source={source} onSource={onSource} disabled={live} />
            <span className="tk-mono lc-meta lc-line">
              {lecture.title} · {lecture.subject} · {lecture.audience} · {hm(lecture.scheduled_start)}–{hm(lecture.scheduled_end)}
            </span>
          </div>
          <div className="lc-rec-stage">
            <div className="lc-rec-clock">
              <span className="tk-mono lc-label tk-wide-only">{live ? T.for : T.ready}</span>
              {/* aria-live off: a clock read out every second helps nobody. */}
              <p className="tk-cd lc-clock" aria-live="off">
                {hours}{mm}<span className={recording ? 'lc-blink lc-red' : 'lc-red'}>:</span>{ss}
              </p>
              <p className="tk-mono lc-chunk-line" aria-live="polite">
                <span>{T.sent(stats.sent, stats.total)}</span>
                {stats.waiting > 0 && (
                  <span className="lc-redtext">
                    {' · '}{T.waiting(stats.waiting)}
                    {/* aria-hidden: the line is read out when it changes, and a
                        number ticking every second would be read out each time.
                        Left out while ending: "End observation" then sends on its
                        own pauses, not on the retry timer. */}
                    {state !== 'ending' && retryIn !== null && <span aria-hidden="true">, {T.retryIn(retryIn)}</span>}
                  </span>
                )}
                {stats.failed > 0 && <span className="lc-redtext"> · {T.refused(stats.failed)}</span>}
              </p>
              <p className="tk-mono lc-meta tk-phone-only">{T.keepOpenPhone}</p>
              {recordingNow && !canKeepAwake && <p className="tk-mono lc-meta lc-redtext">{T.keepScreenOn}</p>}
            </div>
            <Deck state={recording ? 'rec' : 'idle'} counter={`${String(Math.floor(seconds / 60)).padStart(3, '0')}:${ss}`}
              label={recording ? 'Tape deck, recording' : 'Tape deck, stopped'} className="lc-deck-rec-size" />
          </div>
          {error && <p className="lc-alert" role="alert">{error}</p>}
          <ChunkLamps stats={stats} seconds={seconds} live={state === 'recording'} />
        </main>
        <PlanAside topics={lecture.topics} note={TEXT.aside.record} />
      </div>
      <footer className="lc-foot lc-foot-dock">
        <div className="tk-wide-only">
          <span className="tk-mono lc-label">{T.counter}</span>
          <span className="tk-cd lc-counter">{counter(seconds)}</span>
        </div>
        <div className="lc-dock-buttons">
          {state === 'idle' && <button type="button" className="tk-mono tk-big" onClick={start}>{T.start}</button>}
          {state === 'recording' && <button type="button" className="tk-mono tk-big" onClick={end}>{T.end}</button>}
          {state === 'ending' && <button type="button" className="tk-mono tk-big" disabled>{T.ending}</button>}
          {state === 'error' && (
            <button type="button" className="tk-mono tk-big" onClick={stats.total > 0 ? end : start}>
              {stats.total > 0 ? T.retry : T.start}
            </button>
          )}
        </div>
        <span className="tk-mono lc-meta lc-dock-hint tk-wide-only">{T.keepOpen}</span>
      </footer>
    </>
  );
}
