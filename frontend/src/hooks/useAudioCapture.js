/**
 * useAudioCapture — React hook managing microphone capture and WebSocket streaming.
 *
 * Coordinates:
 * 1. Requesting user microphone permissions via getUserMedia.
 * 2. Creating an AudioContext at 16 kHz mono.
 * 3. Loading and mounting the AudioWorkletProcessor (audio-processor.js).
 * 4. Connecting the microphone stream into the AudioWorklet pipeline.
 * 5. Managing the WebSocket lifecycle (session.start, session.started, streaming binary frames, session.end).
 * 6. Live telemetry: frames sent count, instantaneous FPS calculation, status indicators.
 * 7. Routing binary server messages to playback queue.
 * 8. Error handling: microphone denied, connection dropped, provider errors (nothing fails silently).
 * 9. Clean teardown and resource deallocation on stop or unmount.
 * 10. Flushed turns (turnFilter.js): frames and reply messages that still
 *     arrive for a flushed turn are dropped here, before the page sees them.
 * 11. Push-to-talk (docs/contracts.md §2.8): in a "ptt" session the mic stays
 *     open, but frames are sent only during a press (pttPress.js).
 *     pttStart() also stops local playback at once when the agent is busy,
 *     without waiting for the server's audio.flush round trip.
 * 12. Reply language (docs/contracts.md §2.3, v0.10): sent in session.start;
 *     the language the server confirms in session.started is kept, as the mode is.
 * 13. Text input (docs/contracts.md §2.10, v0.13): sendUserText() sends a
 *     typed message. While one is in flight, a BAD_MESSAGE is its
 *     refusal: the page shows it as a quiet note, so it skips the banner.
 * 14. The mic is optional. startCapture(..., withMic false) opens the
 *     session with no mic: no permission prompt, no frames (a typed message
 *     sent with no session open, StudioPage.jsx openTextSession). The mic
 *     graph itself is built and taken apart in micGraph.js.
 * 15. Mock interview (docs/contracts.md section 2.11, v0.14): startCapture's
 *     last argument, interviewId, goes into session.start as interview_id;
 *     sendCommand() sends one of the interview's buttons. Talk passes no id
 *     and never calls sendCommand, so its messages are unchanged.
 */

import { useState, useRef, useCallback, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AUDIO_SAMPLE_RATE,
  AUDIO_FRAME_MS,
  PTT_END_FALLBACK_MS,
  sessionSocketUrl,
} from '../config.js';
import { fetchMe } from '../api/authApi.js';
import { meResult } from '../login/loginState.js';
import {
  buildSessionStart,
  confirmedReplyLanguage,
  formatServerError,
  INTERVIEW_COMMAND_TYPE,
  USER_TEXT_TYPE,
} from '../turnState/turnContracts.js';
import { createTurnFilter } from '../turnState/turnFilter.js';
import { createPttPress, PRESS_STATES } from '../ptt/pttPress.js';
import { micSupportError, openMicGraph, closeMicGraph } from './micGraph.js';
import { logRaw } from '../api/plainError.js';

// The banner's plain sentences for failures on the page's side; the raw
// cause (the socket event, the browser's exception) goes to logRaw.
const CONNECT_FAILED = "Vaani couldn't be reached. Check your connection, then try again.";
const CONNECTION_DROPPED = 'The conversation was cut off. Press Reconnect to continue.';
const MIC_FAILED = "The microphone couldn't be started. Close other apps that use it, then try again.";

export function useAudioCapture() {
  const navigate = useNavigate(); // a refused handshake while signed out -> /login
  const [isCapturing, setIsCapturing] = useState(false);
  const [micStatus, setMicStatus] = useState('idle'); // 'idle' | 'requesting' | 'active' | 'denied' | 'error'
  const [wsStatus, setWsStatus] = useState('disconnected'); // 'disconnected' | 'connecting' | 'connected' | 'ready' | 'error'
  const [sessionId, setSessionId] = useState(null); // session_id from session.started, null when not active
  const [framesSent, setFramesSent] = useState(0);
  const [fps, setFps] = useState(0);
  const [errorMessage, setErrorMessage] = useState(null);
  // The session's input mode as the SERVER confirmed it in session.started.
  const [sessionMode, setSessionMode] = useState('vad'); // 'vad' | 'ptt'
  // The reply language the SERVER confirmed in session.started (v0.10).
  const [sessionReplyLanguage, setSessionReplyLanguage] = useState('any'); // 'any' | 'en' | 'hi'
  const [pressState, setPressState] = useState(PRESS_STATES.IDLE);

  // References to active hardware / network resources for reliable teardown
  const micRef = useRef(null); // openMicGraph()'s graph while the mic runs, else null
  const socketRef = useRef(null);
  const isSessionReadyRef = useRef(false);
  const isIntentionalStopRef = useRef(false);

  // Metrics & barge-in tracking
  const frameCountRef = useRef(0);
  const lastFpsTimeRef = useRef(0);
  const framesSinceLastFpsRef = useRef(0);
  const fpsIntervalRef = useRef(null);
  // Flushed turns, so their late frames are dropped (one per session).
  const turnFilterRef = useRef(null);
  // The latest mic frame handed to the socket, for readMicLevel() only.
  const lastFrameRef = useRef(null);

  // Push-to-talk. Refs, not state: the worklet and socket handlers read them
  // on every frame, and must see the latest value without a re-render.
  const sessionModeRef = useRef('vad');
  const pressRef = useRef(null); // createPttPress(...) for this session
  // The agent's turn while it is thinking or speaking (from turn.state),
  // so a press can flush it locally. null when the agent is not busy.
  const busyTurnIdRef = useRef(null);
  const flushPlaybackRef = useRef(null); // the page's flushPlayback
  // { turnId, at }: a local stop, waiting for the server's audio.flush.
  const localStopRef = useRef(null);
  // True from sendUserText() until the server answers it: turn.state
  // listening (accepted) or error BAD_MESSAGE (refused, contracts.md 2.10).
  const textPendingRef = useRef(false);

  /**
   * Stop the microphone's side only: the FPS counter and the mic graph.
   * The socket is not touched. The first half of stopCapture, which then
   * closes the session.
   */
  const releaseMic = useCallback(() => {
    if (fpsIntervalRef.current) {
      clearInterval(fpsIntervalRef.current);
      fpsIntervalRef.current = null;
    }
    closeMicGraph(micRef.current);
    micRef.current = null;
    lastFrameRef.current = null; // the tape reads 0, not the last frame forever
  }, []);

  /**
   * Stop active capture pipeline and release all resources cleanly.
   *
   * @param {object} [options]
   * @param {boolean} [options.preserveMicDenied=false] - If true, do not overwrite 'denied' mic status.
   */
  const stopCapture = useCallback((options = {}) => {
    isIntentionalStopRef.current = true;

    // 1 to 4. FPS counter, mic tracks, worklet, AudioContext (micGraph.js)
    releaseMic();

    // 5. Send session.end and close WebSocket
    if (socketRef.current) {
      if (
        socketRef.current.readyState === WebSocket.OPEN &&
        isSessionReadyRef.current
      ) {
        try {
          socketRef.current.send(JSON.stringify({ type: 'session.end' }));
        } catch {
          // Socket may already be closing
        }
      }
      socketRef.current.close();
      socketRef.current = null;
    }

    isSessionReadyRef.current = false;
    textPendingRef.current = false;
    // An open press dies with the socket; the server discards its audio.
    if (pressRef.current) pressRef.current.reset();
    pressRef.current = null;
    turnFilterRef.current = null;
    sessionModeRef.current = 'vad';
    busyTurnIdRef.current = null;
    localStopRef.current = null;
    setSessionMode('vad');
    setSessionReplyLanguage('any');
    setIsCapturing(false);

    if (!options.preserveMicDenied) {
      setMicStatus('idle');
    }

    setWsStatus('disconnected');
    setSessionId(null);
    setFps(0);
  }, [releaseMic]);

  /**
   * Clear active error message.
   */
  const clearError = useCallback(() => {
    setErrorMessage(null);
    if (micStatus === 'denied' || micStatus === 'error') {
      setMicStatus('idle');
    }
  }, [micStatus]);

  /**
   * Start microphone capture and WebSocket streaming.
   *
   * @param {function(ArrayBuffer): void} [onBinaryMessage] - callback for playback PCM.
   * @param {function(): void} [onFlushCommand] - callback for audio.flush.
   * @param {string} [persona='default'] - persona name for session.start.
   * @param {function(object): void} [onServerMessage] - callback for JSON messages.
   * @param {'vad'|'ptt'} [mode='vad'] - input mode for session.start (v0.9).
   * @param {'any'|'en'|'hi'} [replyLanguage='any'] - reply language for session.start (v0.10).
   * @param {boolean} [withMic=true] - false: open the session with no mic. No
   *   permission prompt and no frames; typed messages still work.
   */
  const startCapture = useCallback(async (onBinaryMessage, onFlushCommand, persona = 'default', onServerMessage, mode = 'vad', replyLanguage = 'any', withMic = true, interviewId = null) => {
    if (isCapturing) {
      return;
    }

    isIntentionalStopRef.current = false;
    // Local consts as well as refs: this session's handlers keep using THEIR
    // filter even if a later session has replaced the ref.
    const filter = createTurnFilter();
    turnFilterRef.current = filter;
    flushPlaybackRef.current = onFlushCommand;
    setErrorMessage(null);
    setFramesSent(0);
    setFps(0);
    frameCountRef.current = 0;
    framesSinceLastFpsRef.current = 0;
    lastFpsTimeRef.current = performance.now();

    // Verify browser support (only the mic needs it; a socket always works)
    const unsupported = withMic ? micSupportError() : null;
    if (unsupported) {
      setErrorMessage(unsupported);
      setMicStatus('error');
      return;
    }

    try {
      // Steps A to D: the mic and its audio graph (micGraph.js). Skipped for
      // a mic-less session: workletNode stays null, so no frame is ever produced.
      let workletNode = null;
      if (withMic) {
        setMicStatus('requesting');
        const graph = await openMicGraph();
        micRef.current = graph;
        workletNode = graph.workletNode;
        setMicStatus('active');
      }

      // Step E: Connect WebSocket
      setWsStatus('connecting');
      // Same origin as the page: Vite's proxy forwards /ws to the backend.
      const socket = new WebSocket(sessionSocketUrl());
      socket.binaryType = 'arraybuffer';
      socketRef.current = socket;
      let opened = false; // did the handshake succeed? (see onerror)

      // One push-to-talk press at a time; used only if the server confirms
      // a "ptt" session. None without a mic: a press is audio frames.
      const press = workletNode && createPttPress({
        send: (message) => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify(message));
          }
        },
        // The worklet answers with its last frame, then { type: 'last-frame' }.
        requestLastFrame: () => workletNode.port.postMessage('flush'),
        fallbackMs: PTT_END_FALLBACK_MS,
        onChange: setPressState,
      });
      pressRef.current = press;

      socket.onopen = () => {
        opened = true;
        setWsStatus('connected');
        socket.send(
          JSON.stringify(
            buildSessionStart({
              persona,
              mode,
              replyLanguage,
              audio: { sample_rate: AUDIO_SAMPLE_RATE, channels: 1, frame_ms: AUDIO_FRAME_MS },
              interviewId,
            }),
          ),
        );
      };

      socket.onmessage = (event) => {
        if (event.data instanceof ArrayBuffer) {
          // A frame of a flushed turn (by audio.flush, or by a local
          // push-to-talk stop) is stale: discard it.
          if (filter.dropFrame()) {
            return;
          }
          if (typeof onBinaryMessage === 'function') {
            onBinaryMessage(event.data);
          }
          return;
        }

        try {
          const msg = JSON.parse(event.data);
          // audio.start/end and agent.text/done of a flushed turn never
          // reach the page (turnFilter.js says which messages).
          if (filter.dropMessage(msg)) {
            return;
          }
          if (msg.type === 'session.started') {
            isSessionReadyRef.current = true;
            setSessionId(msg.session_id ?? null);
            // The server's mode wins: an older server answers without one,
            // and then the session is hands-free whatever we asked for.
            const confirmedMode = msg.mode === 'ptt' ? 'ptt' : 'vad';
            sessionModeRef.current = confirmedMode;
            setSessionMode(confirmedMode);
            // Same rule for the reply language: the server's answer is shown.
            setSessionReplyLanguage(confirmedReplyLanguage(msg));
            setWsStatus('ready');
          } else if (msg.type === 'audio.flush') {
            const flushTurnId = msg.turn_id;
            filter.flush(flushTurnId);
            const localStop = localStopRef.current;
            if (localStop && localStop.turnId === flushTurnId) {
              // How much sooner the speaker went quiet than it would have
              // waiting for the server: local stop -> this audio.flush.
              console.info(
                `[useAudioCapture] ptt local stop -> audio.flush: ${Math.round(performance.now() - localStop.at)} ms`,
              );
              localStopRef.current = null;
            }
            // Stops playback even if a local stop already did (harmless).
            if (typeof onFlushCommand === 'function') {
              onFlushCommand();
            }
            if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
              try {
                socketRef.current.send(
                  JSON.stringify({
                    type: 'flush.ack',
                    turn_id: typeof flushTurnId === 'string' ? flushTurnId : (flushTurnId ?? ''),
                    client_ts: performance.now(),
                  })
                );
              } catch (ackErr) {
                console.warn('[useAudioCapture] Failed to send flush.ack:', ackErr);
              }
            }
          } else if (msg.type === 'error' && msg.code === 'BAD_MESSAGE' && textPendingRef.current) {
            // The refusal of the user.text in flight. No banner: the page's
            // Write in box shows the server's message as a quiet note.
            textPendingRef.current = false;
          } else if (msg.type === 'error') {
            // The banner says it in plain words; the code and the server's
            // text (the failing stage, a provider's error) go to the debug log.
            setErrorMessage(formatServerError(msg.code, msg.message));
            logRaw(`conversation error (${msg.code})`, msg.message);
          } else if (msg.type === 'turn.state') {
            // Remember the agent's turn while it is busy: a speak press
            // flushes exactly that turn locally (pttStart).
            busyTurnIdRef.current =
              msg.state === 'thinking' || msg.state === 'speaking' ? msg.turn_id : null;
            if (msg.state === 'listening') {
              textPendingRef.current = false; // a user.text in flight was accepted
              // Every error code is non-fatal (contracts.md 2.3). Once the user
              // starts a new turn, the previous turn's error is stale: clear it.
              // Connection and mic errors cannot arrive here (the socket is open
              // and audio is flowing), so this never hides one of those.
              setErrorMessage(null);
            }
          }

          if (typeof onServerMessage === 'function') {
            onServerMessage(msg);
          }
        } catch (parseErr) {
          console.warn('[useAudioCapture] Unparseable server message:', parseErr);
        }
      };

      socket.onerror = (evt) => {
        logRaw('conversation socket error', evt);
        setWsStatus('error');
        const failed = CONNECT_FAILED;
        if (opened) {
          setErrorMessage(failed);
          return;
        }
        // Never opened. Either the backend REFUSED the handshake (no valid
        // session cookie, e.g. it expired; or an origin it does not allow),
        // or it is not running. The browser hides the backend's 403 and
        // reports both the same way (close code 1006), so ask /auth/me:
        // 401 means signed out -> /login (leaving /talk unmounts the page,
        // and its cleanup closes the mic). Anything else: the usual error.
        fetchMe().then(({ status }) => {
          if (meResult(status) === 'out') navigate('/login', { replace: true });
          else setErrorMessage(failed);
        });
      };

      socket.onclose = (evt) => {
        const wasSessionActive = isSessionReadyRef.current;
        setWsStatus('disconnected');
        isSessionReadyRef.current = false;
        if (press) press.reset(); // nothing more can be sent on this socket
        setIsCapturing(false);

        // If closed unexpectedly while active, report connection dropped
        if (wasSessionActive && !isIntentionalStopRef.current && !evt.wasClean) {
          setErrorMessage(CONNECTION_DROPPED);
        }
      };

      // Step F: Listen for frames from AudioWorklet and stream over WebSocket.
      // No worklet (a mic-less session): no handler, so nothing is ever sent here.
      if (workletNode) workletNode.port.onmessage = (event) => {
        const frameBuffer = event.data;

        // Not a frame: the worklet's answer to a push-to-talk stop. Every
        // frame of the press was handled before this message (port order),
        // so ptt.end can go now.
        if (!(frameBuffer instanceof ArrayBuffer)) {
          if (frameBuffer && frameBuffer.type === 'last-frame') {
            press.lastFrameSent();
          }
          return;
        }

        // Push-to-talk: frames only while a press is open (contracts.md 2.8).
        // The mic stays open between presses; those frames are just not sent.
        if (sessionModeRef.current === 'ptt' && !press.sendsFrames()) {
          return;
        }

        // Read-only tap for the Studio tape (readMicLevel): keep a reference
        // to the frame about to be sent. One assignment, no copy, no maths.
        lastFrameRef.current = frameBuffer;

        if (
          socketRef.current &&
          socketRef.current.readyState === WebSocket.OPEN &&
          isSessionReadyRef.current
        ) {
          socketRef.current.send(frameBuffer);
          frameCountRef.current += 1;
          framesSinceLastFpsRef.current += 1;
          setFramesSent(frameCountRef.current);
        }
      };

      // Step G: Start rolling FPS counter (frames per second: mic only)
      if (withMic) fpsIntervalRef.current = setInterval(() => {
        const now = performance.now();
        const elapsedSec = (now - lastFpsTimeRef.current) / 1000;
        if (elapsedSec > 0) {
          const currentFps = Math.round(framesSinceLastFpsRef.current / elapsedSec);
          setFps(currentFps);
        }
        framesSinceLastFpsRef.current = 0;
        lastFpsTimeRef.current = now;
      }, 1000);

      setIsCapturing(true);
    } catch (err) {
      logRaw('audio capture failed to start', err);
      if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
        stopCapture({ preserveMicDenied: true });
        setMicStatus('denied');
        setErrorMessage('Microphone access was denied. Please allow microphone permissions in your browser.');
      } else {
        stopCapture();
        setMicStatus('error');
        setErrorMessage(MIC_FAILED);
      }
    }
  }, [isCapturing, stopCapture, navigate]);

  /**
   * Speak pressed (push-to-talk sessions only).
   *
   * If the agent is thinking or speaking, its turn is flushed HERE, before
   * ptt.start goes out: playback stops now, not one server round trip later,
   * and frames of that turn still on the wire are dropped by the filter. The
   * server then barges in on the press and sends audio.flush as usual.
   *
   * @returns {string|null} the agent turn cut locally, or null if none was.
   */
  const pttStart = useCallback(() => {
    const press = pressRef.current;
    if (sessionModeRef.current !== 'ptt' || !press || press.state !== PRESS_STATES.IDLE) {
      return null;
    }
    const cutTurnId = busyTurnIdRef.current;
    if (cutTurnId) {
      turnFilterRef.current.flush(cutTurnId);
      localStopRef.current = { turnId: cutTurnId, at: performance.now() };
    }
    // Always: even after the server says idle, the browser may still be
    // playing the end of a reply, and the user wants to talk now.
    if (typeof flushPlaybackRef.current === 'function') {
      flushPlaybackRef.current();
    }
    press.start();
    return cutTurnId;
  }, []);

  /**
   * Send a typed message as user.text (contracts.md 2.10). The
   * page checks the limits first (talk/writeIn.js); the server checks again.
   *
   * @returns {boolean} false if no session is open (nothing was sent).
   */
  const sendUserText = useCallback((text) => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN || !isSessionReadyRef.current) {
      return false;
    }
    textPendingRef.current = true;
    socket.send(JSON.stringify({ type: USER_TEXT_TYPE, text }));
    return true;
  }, []);

  /**
   * One of the mock interview's buttons (next, redo, repeat, hint, skip,
   * end) as interview.command. @returns {boolean} false if no session is open.
   */
  const sendCommand = useCallback((command) => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN || !isSessionReadyRef.current) {
      return false;
    }
    socket.send(JSON.stringify({ type: INTERVIEW_COMMAND_TYPE, command }));
    return true;
  }, []);

  /** Stop pressed: ptt.end follows once the worklet's last frame is sent. */
  const pttStop = useCallback(() => {
    if (pressRef.current) {
      pressRef.current.stop();
    }
  }, []);

  /** The mock interview's auto-split of a long answer (interview/
   *  talkControl.js): ptt.end and ptt.start back to back, no frame lost
   *  (pttPress.js, SPLIT). Talk mode never calls it. */
  const pttSplit = useCallback(() => {
    if (pressRef.current) {
      pressRef.current.split();
    }
  }, []);

  useEffect(() => {
    return () => {
      stopCapture();
    };
  }, [stopCapture]);

  /**
   * Loudness (RMS, 0..1) of the newest mic frame since the last call, or 0
   * if none arrived. For the Studio tape only: called from its animation
   * loop, never from the audio path. It takes the frame (sets the ref to
   * null) so a stopped mic reads 0 instead of its last frame forever.
   */
  const readMicLevel = useCallback(() => {
    const frame = lastFrameRef.current;
    lastFrameRef.current = null;
    if (!frame) return 0;
    const samples = new Int16Array(frame); // a view on the same bytes, not a copy
    if (samples.length === 0) return 0;
    let sum = 0;
    for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
    return Math.sqrt(sum / samples.length) / 32768;
  }, []);

  return {
    isCapturing,
    micStatus,
    wsStatus,
    sessionId,
    framesSent,
    fps,
    errorMessage,
    clearError,
    startCapture,
    stopCapture,
    sessionMode,
    sessionReplyLanguage,
    pressState,
    pttStart,
    pttStop,
    pttSplit,
    readMicLevel,
    sendUserText,
    sendCommand,
  };
}
