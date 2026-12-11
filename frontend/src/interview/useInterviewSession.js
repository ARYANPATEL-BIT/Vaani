/**
 * useInterviewSession -- one live mock interview over the shared socket
 * (SHARED PROTOCOL v0.14, docs/contracts.md 2.11), for SessionScreen.jsx.
 *
 * It joins three existing pieces and adds no protocol of its own:
 *   useAudioCapture (hooks/)   the socket, the mic and push-to-talk: the
 *                              session opens with interviewId (session.start
 *                              interview_id, always mode "ptt"); a voice
 *                              interview opens the mic, a typed one does not
 *   usePlaybackQueue (hooks/)  plays the interviewer's speech as it arrives,
 *                              so every question is spoken automatically
 *   sessionState.js            every message and action goes through
 *                              `reduce`; the screen draws the result
 * The server ends the interview (interview.ended); this hook then closes the
 * socket (session.end) and calls onEnded, so the page reloads the interview,
 * which is scoring by then. A socket that closes before that is "dropped".
 */

import { useCallback, useEffect, useReducer, useRef } from 'react';
import { logRaw } from '../api/plainError.js';
import { useAudioCapture } from '../hooks/useAudioCapture.js';
import { usePlaybackQueue } from '../hooks/usePlaybackQueue.js';
import { PRESS_STATES } from '../ptt/pttPress.js';
import { initialSession, reduce } from './sessionState.js';

export default function useInterviewSession({ interviewId, input, onEnded }) {
  const [state, dispatch] = useReducer(reduce, input, initialSession);
  const { enqueue, flushPlayback, setPlaybackSampleRate } = usePlaybackQueue();
  const capture = useAudioCapture();
  const {
    startCapture, stopCapture, pttStart, pttStop, sendUserText, sendCommand, wsStatus, errorMessage, pressState,
  } = capture;
  const opened = useRef(false); // the socket reached "ready" at least once

  const onServerMessage = useCallback((msg) => {
    if (msg.type === 'audio.start' && msg.sample_rate) setPlaybackSampleRate(msg.sample_rate);
    if (msg.type === 'error') logRaw(`interview socket error (${msg.code})`, msg.message);
    dispatch({ type: 'server', msg });
  }, [setPlaybackSampleRate]);

  // Open the session ONCE, when the screen appears (the Start click before it
  // is the user gesture the browser wants for the mic and the sound).
  // Why a timer: in development React's StrictMode mounts every component,
  // unmounts it and mounts it again, running effects twice. Two starts would
  // open two sockets for one interview; the server would end the interview
  // when the first closed. The throwaway mount's cleanup cancels its timer,
  // so only the real mount starts. Leaving the page closes the session:
  // useAudioCapture's own unmount cleanup calls stopCapture.
  useEffect(() => {
    const timer = setTimeout(() => {
      startCapture(enqueue, flushPlayback, 'default', onServerMessage, 'ptt', 'any', input === 'voice', interviewId);
    }, 0);
    return () => clearTimeout(timer);
    // Once per screen: startCapture changes identity as capture state
    // changes, and a second call would open a second session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The socket's life: "ready" once session.started came; "disconnected"
  // or "error" afterwards, before the end, is a drop.
  useEffect(() => {
    if (wsStatus === 'ready') opened.current = true;
    if (opened.current && (wsStatus === 'disconnected' || wsStatus === 'error')) dispatch({ type: 'closed' });
  }, [wsStatus]);

  // The end: close the socket ourselves (a clean close, not a drop), then
  // let the page show the scoring screen.
  useEffect(() => {
    if (state.phase !== 'ended') return undefined;
    const timer = setTimeout(() => { stopCapture(); onEnded(); }, 1500); // the closing line plays
    return () => clearTimeout(timer);
  }, [state.phase, stopCapture, onEnded]);

  // Push-to-talk: the screen asks (talkStart / talkStop), pttPress.js does
  // it, and its REAL state drives the phase: a press the hook refused (no
  // mic yet) never shows "recording", and "transcribing" starts when the
  // press is really over (its last frame and ptt.end sent).
  const wasHolding = useRef(false);
  useEffect(() => {
    if (pressState === PRESS_STATES.HOLDING) {
      wasHolding.current = true;
      dispatch({ type: 'press.start' });
    } else if (wasHolding.current) { // stopping, or already idle (React may skip a step)
      wasHolding.current = false;
      dispatch({ type: 'press.end' });
    }
  }, [pressState]);
  const talkStart = useCallback(() => { pttStart(); }, [pttStart]);
  const talkStop = useCallback(() => { pttStop(); }, [pttStop]);
  const sendText = useCallback((text) => {
    if (sendUserText(text)) dispatch({ type: 'text.sent' });
  }, [sendUserText]);
  const command = useCallback((name) => {
    // A button cuts the interviewer's speech on the server; stop it here at
    // once too, as a press does (pttStart), not a round trip later.
    flushPlayback();
    if (sendCommand(name)) dispatch({ type: 'command.sent' });
  }, [sendCommand, flushPlayback]);

  return { state, talkStart, talkStop, sendText, command, connectionError: errorMessage };
}
