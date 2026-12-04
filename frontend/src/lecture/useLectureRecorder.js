/**
 * useLectureRecorder -- record a lecture in the browser and send it in chunks.
 *
 * WHY RESTART THE RECORDER. The backend decodes every chunk on its own, so
 * each chunk must be a COMPLETE audio file (with its header). MediaRecorder's
 * timeslice option does not give that: only its first blob has the header.
 * So every LECTURE_CHUNK_MS a NEW MediaRecorder starts on the same
 * microphone stream, and only then is the old one stopped: the two overlap
 * for a few milliseconds, so no speech falls into a gap. A stopped recorder
 * hands over one complete file; that file is the chunk.
 *
 * Each chunk goes into chunkQueue.js, which sends it and keeps it for a retry
 * if the post fails. "End lecture" stops the last recorder, waits until every
 * chunk is on the server, then calls finish.
 *
 * THE RETRY COUNTDOWN. A chunk that failed waits for the retry timer
 * (setInterval every LECTURE_RETRY_MS). Each time that timer fires it writes
 * down when it will fire next (r.retryAt); a second, quarter-second timer
 * only turns that moment into whole seconds for the screen (retryIn). So
 * the "trying again in 4 s" on screen is the real timer, read, not a guess.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  LECTURE_CHUNK_MS, LECTURE_FINISH_ATTEMPTS, LECTURE_FINISH_PAUSE_MS, LECTURE_RETRY_MS,
} from '../config.js';
import { MIC_CONSTRAINTS } from '../voice/useMicRecorder.js';
import { finishLecture, postChunk } from './lectureApi.js';
import { createChunkQueue } from './chunkQueue.js';

const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

export function useLectureRecorder(lectureId, onFinished) {
  // idle | recording | ending | error (ending: stopping and sending the rest)
  const [state, setState] = useState('idle');
  const [seconds, setSeconds] = useState(0);
  const [stats, setStats] = useState({ total: 0, sent: 0, failed: 0, waiting: 0, states: [] });
  const [error, setError] = useState(null);
  const [retryIn, setRetryIn] = useState(null); // whole seconds until the retry timer fires
  const run = useRef(null); // everything of the current recording, outside React state

  const refresh = useCallback(() => setStats(run.current.queue.stats()), []);

  /** Send what waits in the queue, then update the counters. */
  const drain = useCallback(async () => {
    await run.current.queue.drain();
    refresh();
  }, [refresh]);

  /** Start a recorder; its finished file goes to the queue. */
  const startRecorder = useCallback((r) => {
    const recorder = new MediaRecorder(r.stream);
    const parts = [];
    const startMs = performance.now() - r.t0; // where this chunk begins in the lecture
    const seq = r.nextSeq;
    r.nextSeq += 1;
    recorder.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
    recorder.onstop = () => {
      if (parts.length) {
        r.queue.add({ seq, offsetMs: startMs, blob: new Blob(parts, { type: recorder.mimeType }) });
        refresh();
        drain();
      }
      r.stopped?.(); // "End lecture" waits for the last file
    };
    recorder.start();
    r.recorder = recorder;
    r.cycleStart = performance.now();
  }, [drain, refresh]);

  const start = useCallback(async () => {
    setError(null);
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia(MIC_CONSTRAINTS);
    } catch (err) {
      setError(`The microphone could not be opened (${err.name}).`);
      setState('error');
      return;
    }
    const startedAt = new Date().toISOString();
    const r = {
      stream, nextSeq: 0, t0: performance.now(), recorder: null, cycleStart: 0, timer: null,
      retry: null, retryAt: 0, countdown: null,
      queue: createChunkQueue({
        send: (item) => postChunk(lectureId, { ...item, recordingStartedAt: startedAt })
          // 409/413/422: the server refused these bytes; sending them again cannot help.
          .then((res) => ({ ok: !res.error, retry: !(res.status >= 400 && res.status < 500) })),
      }),
    };
    run.current = r;
    startRecorder(r);
    setSeconds(0);
    setState('recording');
    r.timer = setInterval(() => {
      setSeconds((performance.now() - r.t0) / 1000);
      if (performance.now() - r.cycleStart >= LECTURE_CHUNK_MS) {
        const old = r.recorder;
        startRecorder(r); // the new one first, so no sound is lost between the two
        old.stop();
      }
    }, 250);
    // A failed post is tried again on every tick of this timer.
    r.retryAt = performance.now() + LECTURE_RETRY_MS;
    r.retry = setInterval(() => {
      r.retryAt = performance.now() + LECTURE_RETRY_MS; // when this timer fires next
      drain();
    }, LECTURE_RETRY_MS);
    // At least 1: at the very moment of a retry the post is on its way.
    r.countdown = setInterval(() => {
      setRetryIn(Math.max(1, Math.ceil((r.retryAt - performance.now()) / 1000)));
    }, 250);
  }, [lectureId, drain, startRecorder]);

  /** Stop recording, send everything still waiting, then call finish.
   *  Also the "try again" after a failure: the queue still holds what is left. */
  const end = useCallback(async () => {
    const r = run.current;
    setState('ending');
    setError(null);
    clearInterval(r.timer);
    if (r.recorder.state === 'recording') {
      await new Promise((resolve) => { r.stopped = resolve; r.recorder.stop(); });
      r.stopped = null;
    }
    r.stream.getTracks().forEach((t) => t.stop()); // the mic light goes off
    const allSent = await r.queue.drainAll(LECTURE_FINISH_ATTEMPTS, () => sleep(LECTURE_FINISH_PAUSE_MS));
    refresh();
    if (!allSent) {
      setError(`${r.queue.stats().waiting} chunk(s) could not be sent. Check the connection and try again.`);
      setState('error');
      return;
    }
    const res = await finishLecture(lectureId);
    if (res.error) {
      setError(res.error);
      setState('error');
      return;
    }
    clearInterval(r.retry);
    clearInterval(r.countdown);
    setState('idle');
    onFinished();
  }, [lectureId, onFinished, refresh]);

  // Leaving the page mid-recording releases the microphone and the timers.
  useEffect(() => () => {
    const r = run.current;
    if (!r) return;
    clearInterval(r.timer);
    clearInterval(r.retry);
    clearInterval(r.countdown);
    r.stream.getTracks().forEach((t) => t.stop());
  }, []);

  return { state, seconds, stats, error, retryIn, start, end };
}
