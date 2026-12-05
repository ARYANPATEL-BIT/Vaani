/**
 * StudioPage -- the /talk conversation page, "Studio" design.
 *
 * A VISUAL rewrite of the old ConversationPage. The conversation itself is
 * unchanged: the same hooks, and the same four handlers (handleServerMessage,
 * handleConnect, handleSpeak, handleDisconnect) and reset effect, with the
 * same statements in the same order (comments shortened). handleConnect
 * passes onServerMessage, which runs handleServerMessage first. The page
 * only READS what the hooks expose.
 *
 * Studio additions, all on the page side:
 * - onServerMessage: calls handleServerMessage first, unchanged, then notes
 *   the session start time, barge-ins (for CUT) and telemetry.
 * - the tape (useStudioTape.js), fed by readMicLevel / readPlaybackLevel.
 * - DEV only: ?preview=listening|thinking|speaking|cut (studioPreview.js).
 * - Write in (WriteIn.jsx) and the Sign panel (sign/SignPanel.jsx): both
 *   send user.text through useWriteIn.js. Write in renders only while the
 *   Sign panel is open (sign !== 'off'); with Sign off the Script is as before. onServerMessage offers every
 *   message to writeIn.handle first: a refusal of the text in flight is
 *   its note, not the end of a reply. transcript.final takes the turn's
 *   source ('typed' / 'signed') for the Script's tag.
 * - Sign has no Talk and no End and never uses the mic (signSession.js):
 *   the camera going live, or a Write in Send with the camera off, opens a
 *   session with no mic; Sign on during a spoken session stops the mic and
 *   keeps the session; closing Sign (Sign · on, Esc, or leaving the page)
 *   ends it. handleConnect opens a mic-less session while Sign is open, so
 *   the banner's Reconnect does too.
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import { useLoaderData, useSearchParams } from 'react-router-dom';
import { useAudioCapture } from '../hooks/useAudioCapture.js';
import { usePlaybackQueue } from '../hooks/usePlaybackQueue.js';
import { useTranscript } from '../hooks/useTranscript.js';
import { useTurnState } from '../hooks/useTurnState.js';
import { useLatencyTelemetry } from '../hooks/useLatencyTelemetry.js';
import useReducedMotion from '../landing/useReducedMotion.js';
import { SIGN_BUTTON, TEXT, VIEWS } from './talkContent.js';
import { viewFor, isCutMessage, cutStillLatched, timecode } from './studioState.js';
import { sessionOnSignStart, micStep, sessionOnSignClose } from './signSession.js';
import { previewFor } from './studioPreview.js';
import useStudioTape from './useStudioTape.js';
import OnAirShell from './OnAirShell.jsx';
import useInkMode from './useInkMode.js';
import StudioHeader from './StudioHeader.jsx';
import StudioErrorBanner from './StudioErrorBanner.jsx';
import StatusWord from './StatusWord.jsx';
import LiveLine from './LiveLine.jsx';
import TapeBox from './TapeBox.jsx';
import ScriptColumn from './ScriptColumn.jsx';
import StudioDock from './StudioDock.jsx';
import WriteIn from './WriteIn.jsx';
import useWriteIn from './useWriteIn.js';
import SignPanel from '../sign/SignPanel.jsx';
import './studioLive.css';
import './studioParts.css';

export default function StudioPage() {
  const [selectedPersona, setSelectedPersona] = useState('default');
  const [selectedMode, setSelectedMode] = useState('vad');
  const [selectedReplyLanguage, setSelectedReplyLanguage] = useState('any');
  // The Sign panel: 'off' | 'on' | 'closing'. Closing lets the panel zoom
  // back into the TV and stop the camera; it then calls signClosed.
  const [sign, setSign] = useState('off');

  const { enqueue, flushPlayback, setPlaybackSampleRate, readPlaybackLevel } = usePlaybackQueue();
  const { turnState, processTurnMessage, resetTurnState } = useTurnState();
  const {
    finalTranscriptEntries, currentPartialTranscript, currentAgentPartial,
    updatePartial, finalizeTurn, appendAgentDelta, finalizeAgentTurn,
    interruptAgentTurn, clearActivePartial, resetTranscript,
  } = useTranscript();
  const {
    isCapturing, micStatus, wsStatus, errorMessage, clearError, startCapture, stopCapture, stopMic,
    sessionMode, sessionReplyLanguage, pressState, pttStart, pttStop, readMicLevel, sendUserText,
  } = useAudioCapture();
  const { telemetryData, processServerMessage: processTelemetry, resetTelemetry } = useLatencyTelemetry();

  const isTransitioning = wsStatus === 'connecting' || wsStatus === 'connected';
  const isConnected = wsStatus === 'ready';
  // A ref, because openSignSession (below) is built from handleConnect,
  // which itself needs writeIn: the ref breaks that circle.
  const openSignSessionRef = useRef(null);
  const openSession = useCallback(() => openSignSessionRef.current?.(), []);
  const writeIn = useWriteIn({ sendUserText, wsStatus, turnState, openSession });
  const { handle: writeInHandle, takeSource } = writeIn;
  // Once session.started has arrived, the server's reply language is shown.
  const shownReplyLanguage = isConnected ? sessionReplyLanguage : selectedReplyLanguage;

  // ── Unchanged from ConversationPage.jsx ──────────────────────────────
  // Central server message router: protocol events to audio, transcript
  // and turn state.
  const handleServerMessage = useCallback((msg) => {
    if (!msg || typeof msg !== 'object') return;
    // Dynamic sample rate for Piper TTS (declared in audio.start)
    if (msg.type === 'audio.start' && msg.sample_rate) {
      setPlaybackSampleRate(msg.sample_rate);
    }
    // User speech transcripts
    if (msg.type === 'transcript.partial') {
      updatePartial(msg.text);
    } else if (msg.type === 'transcript.final') {
      finalizeTurn(msg.text, { source: takeSource() });
    }
    // Backend turn state transitions
    if (msg.type === 'turn.state') {
      processTurnMessage(msg);
      if (msg.state === 'cancelling') {
        interruptAgentTurn('Interrupted', msg.turn_id);
      }
    }
    // Streaming agent replies. The turn_id is kept on the entry, so a later
    // audio.flush for that turn can still mark it interrupted.
    if (msg.type === 'agent.text') {
      processTurnMessage(msg);
      appendAgentDelta(msg.delta, msg.turn_id);
    } else if (msg.type === 'agent.done') {
      processTurnMessage(msg);
      finalizeAgentTurn(msg.text, msg.turn_id);
    }
    // Audio flush command (cancellation). Also marks a reply that was
    // already complete (agent.done) but still playing.
    if (msg.type === 'audio.flush') {
      interruptAgentTurn('Interrupted', msg.turn_id);
    }
    // Server error: the reply text already streamed is KEPT as a transcript
    // line (no agent.done follows TTS_FAILED); only the user's partial is
    // cleared. The banner says what went wrong.
    if (msg.type === 'error') {
      finalizeAgentTurn();
      updatePartial(null);
    }
  }, [setPlaybackSampleRate, updatePartial, finalizeTurn, takeSource, processTurnMessage, appendAgentDelta, finalizeAgentTurn, interruptAgentTurn]);

  // ── Studio: watch the same messages, after the handler above ─────────
  const startRef = useRef(null);  // performance.now() at session.started
  const cutsRef = useRef([]);     // session seconds of every barge-in (tape)
  const latchedRef = useRef(false);
  const [startWall, setStartWall] = useState(null); // Date.now() at session.started
  const [cutAt, setCutAt] = useState(null);         // seconds of the latched cut

  const onServerMessage = useCallback((msg) => {
    if (writeInHandle(msg)) return; // a refused user.text: shown as a note, nothing else
    handleServerMessage(msg);
    if (!msg || typeof msg !== 'object') return;
    processTelemetry(msg); // ignores everything but telemetry messages
    if (msg.type === 'session.started') {
      startRef.current = performance.now();
      cutsRef.current = [];
      latchedRef.current = false;
      setStartWall(Date.now());
      setCutAt(null);
      resetTelemetry();
    } else if (isCutMessage(msg)) {
      // One barge-in sends both turn.state cancelling and audio.flush:
      // the latch makes it one cut.
      if (!latchedRef.current && startRef.current !== null) {
        const s = (performance.now() - startRef.current) / 1000;
        latchedRef.current = true;
        cutsRef.current = [...cutsRef.current, s];
        setCutAt(s);
      }
    } else if (msg.type === 'turn.state' && !cutStillLatched(msg.state)) {
      latchedRef.current = false;
      setCutAt(null);
    }
  }, [writeInHandle, handleServerMessage, processTelemetry, resetTelemetry]);

  // ── Unchanged from ConversationPage.jsx (but for onServerMessage, and
  // the last argument: no mic while the Sign panel is open) ────────────
  const handleConnect = useCallback(() => {
    if (isCapturing) return;
    resetTranscript();
    resetTurnState();
    startCapture(enqueue, flushPlayback, selectedPersona, onServerMessage, selectedMode, selectedReplyLanguage, sign === 'off');
  }, [isCapturing, resetTranscript, resetTurnState, startCapture, enqueue, flushPlayback, selectedPersona, onServerMessage, selectedMode, selectedReplyLanguage, sign]);

  const handleSpeak = useCallback(() => {
    const cutTurnId = pttStart();
    if (cutTurnId) {
      interruptAgentTurn('Interrupted', cutTurnId);
    }
  }, [pttStart, interruptAgentTurn]);

  const handleDisconnect = useCallback(() => {
    clearActivePartial();
    resetTurnState();
    stopCapture();
  }, [clearActivePartial, resetTurnState, stopCapture]);

  useEffect(() => {
    if (wsStatus === 'disconnected' || wsStatus === 'error') {
      clearActivePartial();
      resetTurnState();
    }
  }, [wsStatus, clearActivePartial, resetTurnState]);

  // ── Sign and the session (the decisions are in signSession.js) ───────
  // The camera went live, or Write in sent with no session: open one if
  // none is open or opening. Talk pressed first? Then that session is kept.
  const openSignSession = useCallback(() => {
    if (sessionOnSignStart({ wsStatus }) === 'open') handleConnect();
  }, [wsStatus, handleConnect]);
  useEffect(() => { openSignSessionRef.current = openSignSession; }, [openSignSession]);

  // Sign on with the mic still running: close a held press, wait for an
  // open spoken turn to end, then stop the mic. Re-asked on every change
  // of these values, so a 'wait' turns into 'stop' by itself.
  useEffect(() => {
    const step = micStep({ signOn: sign === 'on', micOn: micStatus === 'active', turnState, pressState });
    if (step === 'endPress') pttStop();
    else if (step === 'stop') stopMic();
  }, [sign, micStatus, turnState, pressState, pttStop, stopMic]);

  // Sign · on pressed (or Esc while Sign is open). The session ends at the
  // START of the close, not after the zoom: the Talk button is back during
  // the zoom, and a session it opens must not be ended by this close.
  const toggleSign = useCallback(() => {
    if (sign === 'off') {
      setSign('on');
      return;
    }
    if (sign !== 'on') return; // already closing
    if (sessionOnSignClose({ wsStatus }) === 'end') handleDisconnect();
    setSign('closing');
  }, [sign, wsStatus, handleDisconnect]);
  const signClosed = useCallback(() => setSign('off'), []);

  const isMicDenied = micStatus === 'denied';
  const isConnectionDropped = Boolean(errorMessage && errorMessage.toLowerCase().includes('connection'));

  // ── What the page shows ─────────────────────────────────────────────
  const [params] = useSearchParams();
  // DEV only: in a production build this whole expression is `null`.
  const preview = import.meta.env.DEV ? previewFor(params.get('preview')) : null;
  const d = preview
    ? { ...preview, wsStatus: 'ready', isCapturing: true, isConnected: true, cutLatched: preview.cut }
    : {
      wsStatus, turnState, isCapturing, isConnected, cutLatched: cutAt !== null, startWall,
      entries: finalTranscriptEntries, partialUser: currentPartialTranscript, agentPartial: currentAgentPartial,
      readMic: readMicLevel, readPlayback: readPlaybackLevel,
    };
  const fatal = isMicDenied || isConnectionDropped || wsStatus === 'error';
  const view = viewFor({ wsStatus: d.wsStatus, turnState: d.turnState, fatal, cutLatched: d.cutLatched, signing: sign === 'on' });
  const lamp = VIEWS[view].lamp ?? VIEWS[d.turnState]?.lamp ?? VIEWS.ready.lamp;
  const lampTone = view === 'standby' || view === 'offair' ? 'off' : view === 'tuning' ? 'wait' : 'on';

  // Ink mode: the app's dark theme, same storage as the old sidebar toggle
  // (useInkMode.js, shared with /lecture).
  const { ink, toggleInk, style } = useInkMode();

  const me = useLoaderData(); // the signed-in user: whose taught signs to load

  // The tape: one rAF loop, reading the levels by function, never by state.
  const reducedMotion = useReducedMotion();
  const canvasRef = useRef(null);
  const counterRef = useRef(null);
  const scriptRef = useRef(null);
  useEffect(() => {
    if (preview && startRef.current === null) {
      startRef.current = performance.now(); // DEV preview: a session "now"
      if (preview.cut) cutsRef.current = [1.5];
    }
  });
  useStudioTape({ canvasRef, counterRef, startRef, cutsRef }, {
    live: d.isConnected, thinking: d.turnState === 'thinking', reducedMotion,
    readMic: d.readMic, readPlayback: d.readPlayback,
  });

  const settings = {
    persona: selectedPersona, onPersona: setSelectedPersona,
    language: shownReplyLanguage, onLanguage: setSelectedReplyLanguage,
    mode: selectedMode, onMode: setSelectedMode, locked: d.isCapturing,
  };
  const script = {
    entries: d.entries, partialUser: d.partialUser, agentPartial: d.agentPartial,
    thinking: d.turnState === 'thinking', startWall: d.startWall,
  };

  return (
    <OnAirShell ink={ink} onToggleInk={toggleInk} style={style}>
        <StudioHeader settings={settings} lamp={lamp} lampTone={lampTone} ink={ink} onToggleInk={toggleInk} />
        <StudioErrorBanner errorMessage={errorMessage} isMicDenied={isMicDenied} isConnectionDropped={isConnectionDropped}
          isCapturing={isCapturing} onRetry={handleConnect} onDismiss={clearError} />
        <div className="tk-body">
          <main className="tk-stage">
            {sign !== 'off' && (
              <SignPanel me={me} writeIn={writeIn} closing={sign === 'closing'} onClosed={signClosed} onLive={openSignSession}
                honestNote={SIGN_BUTTON.note} />
            )}
            {/* Phone: the Script is hidden while Sign is open, so the box sits under the panel. */}
            {sign !== 'off' && (
              <div className="tk-phone-only"><WriteIn writeIn={writeIn} id="write-in-phone" /></div>
            )}
            {/* Hidden, not removed, while Sign is open: the tape keeps its history. */}
            <div className={sign === 'off' ? 'tk-stage-talk' : 'tk-stage-talk tk-hide'}>
            <StatusWord view={view} cutTimecode={cutAt !== null ? timecode(cutAt) : preview?.cut ? timecode(1.5) : null} />
            <LiveLine view={view} entries={d.entries} partialUser={d.partialUser} agentPartial={d.agentPartial} />
            <TapeBox view={view} persona={selectedPersona} mode={d.isConnected ? sessionMode : selectedMode}
              language={shownReplyLanguage} canvasRef={canvasRef} />
            <div className="tk-phone-only tk-mini-script">
              <ScriptColumn {...script} limit={3} />
            </div>
            </div>
          </main>
          <aside className="tk-aside tk-wide-only" aria-label={TEXT.script}>
            <ScriptColumn {...script} title={TEXT.script} footer latencyMs={telemetryData?.totalMs ?? null} />
            {sign !== 'off' && <WriteIn writeIn={writeIn} />}
          </aside>
        </div>
        <StudioDock isCapturing={d.isCapturing} isConnected={d.isConnected} isTransitioning={isTransitioning}
          sessionMode={sessionMode} pressState={pressState} onConnect={handleConnect}
          onDisconnect={handleDisconnect}
          onSpeak={handleSpeak} onStop={pttStop} onOpenScript={() => scriptRef.current?.showModal()} counterRef={counterRef}
          signOn={sign === 'on'} onToggleSign={toggleSign} />
      <dialog ref={scriptRef} className="tk-sheet tk-sheet-script" aria-label={TEXT.scriptDialog}>
        <ScriptColumn {...script} title={TEXT.script} footer latencyMs={telemetryData?.totalMs ?? null} />
        <button type="button" className="tk-mono tk-pill tk-sheet-close" onClick={() => scriptRef.current?.close()}>
          {TEXT.close}
        </button>
      </dialog>
    </OnAirShell>
  );
}
