/**
 * useInterviewSession -- one live mock interview over the shared socket
 * (SHARED PROTOCOL v0.14, docs/contracts.md 2.11), for SessionScreen.jsx.
 *
 * It joins three existing pieces and adds no protocol of its own:
 *   useAudioCapture (hooks/)   the socket, the mic and the press: the
 *                              session opens with interviewId (session.start
 *                              interview_id, always mode "ptt"); a voice
 *                              interview opens the mic, a typed one does not
 *   usePlaybackQueue (hooks/)  plays the interviewer's speech as it arrives,
 *                              so every question is spoken automatically
 *   sessionState.js            every message and action goes through
 *                              `reduce`; the screen draws the result
 *   talkControl.js             click-to-talk: the toggle, the auto-split of
 *                              a long recording, a button pressed while
 *                              recording
 * The server ends the interview (interview.ended); this hook then closes the
 * socket (session.end) and calls onEnded, so the page reloads the interview,
 * which is scoring by then. A socket that closes before that is "dropped".
 */

import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { logRaw } from '../api/plainError.js';
import {
  INTERVIEW_QUIET_FROM_MS, INTERVIEW_QUIET_LEVEL, INTERVIEW_QUIET_MS, INTERVIEW_SPLIT_AT_MS, INTERVIEW_TICK_MS,
} from '../config.js';
import { useAudioCapture } from '../hooks/useAudioCapture.js';
import { usePlaybackQueue } from '../hooks/usePlaybackQueue.js';
import { PRESS_STATES } from '../ptt/pttPress.js';
import { initialSession, reduce } from './sessionState.js';
import { createTalkControl } from './talkControl.js';

export default function useInterviewSession({ interviewId, input, onEnded }) {
  const [state, dispatch] = useReducer(reduce, input, initialSession);
  const { enqueue, flushPlayback, setPlaybackSampleRate } = usePlaybackQueue();
  const capture = useAudioCapture();
  const {
    startCapture, stopCapture, pttStart, pttStop, pttSplit, readMicLevel, sendUserText, sendCommand, wsStatus,
    errorMessage, pressState,
  } = capture;
  const opened = useRef(false); // the socket reached "ready" at least once
  // One talk control for the screen's life (useState's lazy start: made
  // once). The functions it gets never change identity (useAudioCapture
  // makes them with useCallback and no dependencies).
  const [control] = useState(() => createTalkControl({
    press: { start: pttStart, stop: pttStop, split: pttSplit },
    sendCommand,
    readLevel: readMicLevel,
    now: () => performance.now(),
    limits: {
      splitAtMs: INTERVIEW_SPLIT_AT_MS,
      quietFromMs: INTERVIEW_QUIET_FROM_MS,
      quietMs: INTERVIEW_QUIET_MS,
      quietLevel: INTERVIEW_QUIET_LEVEL,
    },
  }));
  const [elapsedMs, setElapsedMs] = useState(0); // the recording's timer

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
  // or "error" afterwards, before the end, is a drop. A drop while
  // recording also stops the mic: there is nowhere to send it. The pieces
  // already sent were saved by the server as they arrived.
  useEffect(() => {
    if (wsStatus === 'ready') opened.current = true;
    if (opened.current && (wsStatus === 'disconnected' || wsStatus === 'error')) {
      control.dropped();
      dispatch({ type: 'closed' }); // after interview.ended: ignored
      stopCapture(); // the mic; a second call (after the end) changes nothing
    }
  }, [wsStatus, control, stopCapture]);

  // The end: close the socket ourselves (a clean close, not a drop), then
  // let the page show the scoring screen.
  useEffect(() => {
    if (state.phase !== 'ended') return undefined;
    const timer = setTimeout(() => { stopCapture(); onEnded(); }, 1500); // the closing line plays
    return () => clearTimeout(timer);
  }, [state.phase, stopCapture, onEnded]);

  // Click-to-talk: the screen asks (talkToggle), pttPress.js does it, and
  // its REAL state drives the phase: a press the hook refused (no mic yet)
  // never shows "recording", and "transcribing" starts when the press is
  // really over (its last frame and ptt.end sent). An auto-split keeps the
  // press holding throughout, so the phase never leaves "recording".
  // A button pressed while recording waited in the talk control; it goes
  // out once the press is idle (onPress returns it).
  const wasHolding = useRef(false);
  useEffect(() => {
    if (pressState === PRESS_STATES.HOLDING) {
      wasHolding.current = true;
      dispatch({ type: 'press.start' });
    } else if (wasHolding.current) { // stopping, or already idle (React may skip a step)
      wasHolding.current = false;
      dispatch({ type: 'press.end' });
    }
    if (control.onPress(pressState)) dispatch({ type: 'command.sent' });
  }, [pressState, control]);
  // While recording: the timer, and the auto-split check, every tick.
  const recording = pressState === PRESS_STATES.HOLDING;
  useEffect(() => {
    if (!recording) return undefined;
    const timer = setInterval(() => setElapsedMs(control.tick()), INTERVIEW_TICK_MS);
    return () => {
      clearInterval(timer);
      setElapsedMs(0); // the next recording's timer starts at 0:00
    };
  }, [recording, control]);
  const talkToggle = useCallback(() => control.toggle(), [control]);
  const sendText = useCallback((text) => {
    if (sendUserText(text)) dispatch({ type: 'text.sent' });
  }, [sendUserText]);
  const command = useCallback((name) => {
    // A button cuts the interviewer's speech on the server; stop it here at
    // once too, as a press does (pttStart), not a round trip later.
    flushPlayback();
    // While recording, the recording is sent first and the button waits
    // (talkControl.command): "sent" is shown when it really goes out.
    if (control.command(name)) dispatch({ type: 'command.sent' });
  }, [control, flushPlayback]);

  return { state, elapsedMs, talkToggle, sendText, command, connectionError: errorMessage };
}
