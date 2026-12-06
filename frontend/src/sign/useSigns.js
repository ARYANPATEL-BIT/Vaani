/**
 * useSigns -- what the Sign panel knows and does with each video frame:
 * the user's taught signs, the live guess, the caption, and Teach captures.
 * The mode: 'isl' (the default: Indian Sign Language words, useIsl.js),
 * 'sign' (shown as "My signs": the user's taught signs) or 'teach'. The
 * caption is shared: ISL words join it through addWord.
 * The camera itself is useHandTracker.js; the maths is in handMath.js and
 * holdRule.js; storage is signStore.js. This hook only joins them.
 *
 * onFrame(hand, aspect, now) runs once per new video frame:
 *   My signs    normalise the hand -> nearest taught word (k = 5) -> the
 *               1 s hold rule -> on 'accepted', the word joins the caption.
 *   Teach mode  while capturing, keep one snapshot every
 *               SIGN_CAPTURE_MS / SIGN_SNAPSHOTS, but ONLY from frames that
 *               have a hand; at SIGN_SNAPSHOTS, save the word.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { SIGN_CAPTURE_MS, SIGN_HOLD_MS, SIGN_K, SIGN_MAX_DISTANCE, SIGN_SNAPSHOTS } from '../config.js';
import { nearestWord, normaliseHand } from './handMath.js';
import { createHoldRule } from './holdRule.js';
import { loadSigns, saveSigns, toSamples, withWord, withoutWord } from './signStore.js';

const SNAPSHOT_GAP_MS = SIGN_CAPTURE_MS / SIGN_SNAPSHOTS;

export default function useSigns(me) {
  const [signs, setSigns] = useState(() => loadSigns(me));
  const samples = useMemo(() => toSamples(signs), [signs]);
  const [mode, setModeState] = useState('isl');   // 'isl' | 'sign' | 'teach'
  const [hasHand, setHasHand] = useState(false);
  const [live, setLive] = useState(null);         // holdRule output, or null
  const [caption, setCaption] = useState([]);     // accepted words, in order
  const [capture, setCapture] = useState(null);   // { word, count } while capturing
  const [saveFailed, setSaveFailed] = useState(false);

  // One hold rule for the panel's life (useState's initialiser runs once).
  const [rule] = useState(() => createHoldRule({ holdMs: SIGN_HOLD_MS, maxDistance: SIGN_MAX_DISTANCE }));
  // Refs: onFrame runs from the camera loop and must see the latest values
  // without being recreated on every render. Synced after each render.
  const captureRef = useRef(null); // { word, vecs: [], lastAt }
  const state = useRef({ mode, samples, signs });
  useEffect(() => { state.current = { mode, samples, signs }; }, [mode, samples, signs]);

  const onFrame = useCallback((hand, aspect, now) => {
    setHasHand((had) => (had === Boolean(hand) ? had : Boolean(hand)));
    const vec = hand ? normaliseHand(hand, aspect) : null;
    const { mode: m, samples: s, signs: all } = state.current;

    if (m === 'isl') return; // no hand frames come in ISL mode (useHandTracker)
    if (m === 'teach') {
      const c = captureRef.current;
      if (!c || !vec || now - c.lastAt < SNAPSHOT_GAP_MS) return; // no hand: skip the frame
      c.vecs.push(vec);
      c.lastAt = now;
      setCapture({ word: c.word, count: c.vecs.length });
      if (c.vecs.length >= SIGN_SNAPSHOTS) {
        captureRef.current = null;
        const next = withWord(all, c.word, c.vecs);
        setSigns(next);
        setSaveFailed(!saveSigns(me, next));
        setCapture(null);
      }
      return;
    }

    const guess = vec && s.length ? nearestWord(vec, s, SIGN_K) : null;
    const result = rule.step(guess, now);
    setLive(result);
    if (result.status === 'accepted') setCaption((words) => [...words, result.word]);
  }, [me, rule]);

  const setMode = useCallback((next) => {
    captureRef.current = null;
    setCapture(null);
    rule.reset();
    setLive(null);
    setModeState(next);
  }, [rule]);

  /** Teach: start taking snapshots of `word` (lower case, trimmed). */
  const startCapture = useCallback((word) => {
    const w = word.trim().toLowerCase();
    if (!w || captureRef.current) return;
    captureRef.current = { word: w, vecs: [], lastAt: -Infinity };
    setCapture({ word: w, count: 0 });
  }, []);

  const forget = useCallback((word) => {
    const next = withoutWord(state.current.signs, word);
    setSigns(next);
    setSaveFailed(!saveSigns(me, next));
  }, [me]);

  const clearCaption = useCallback(() => setCaption([]), []);
  const addWord = useCallback((word) => setCaption((words) => [...words, word]), []);

  return {
    signs, samples, mode, setMode, hasHand, live, caption, clearCaption, addWord,
    capture, startCapture, forget, saveFailed, onFrame,
  };
}
