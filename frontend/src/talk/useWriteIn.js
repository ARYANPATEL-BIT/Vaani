/**
 * useWriteIn -- the one send path for text on /talk: the Write in box
 * ("You · typed") and the Sign panel's caption ("You · signed") both go
 * through submit(). It sends user.text on the conversation socket
 * (docs/contracts.md 2.10) and follows the server's answer.
 *
 * The life of one message:
 *   1. submit(): the page's own checks (writeIn.js). Refused: a note for
 *      that source, nothing sent, the text stays where it is.
 *   2. No session open (Sign is on but the camera is off): the message
 *      WAITS. openSession() asks the page to open the same mic-less session
 *      the camera would (signSession.js), and the message is sent the
 *      moment session.started arrives (wsStatus 'ready'). If the session
 *      fails to open instead, the message is dropped with the
 *      sessionFailed note; the text is still in the box.
 *   3. Sent: the message is "in flight" (inFlight = 'typed' or 'signed').
 *      inFlight is also set while it waits in step 2, so the box shows
 *      "Sending..." and cannot be edited.
 *   4. The server answers with ONE of:
 *      - turn.state listening: accepted. The caller's onAccepted runs (it
 *        empties its box) and the source is kept for the transcript.final
 *        that follows, so the Script can tag the turn.
 *      - error BAD_MESSAGE: refused. The server's own message becomes the
 *        note; the text was never removed, so it is still there.
 *
 * handle(msg) is called by the page for every server message BEFORE its
 * own router, and returns true for a refusal it has dealt with (the router
 * must not treat that error as the end of a reply).
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { checkWriteIn, WRITE_IN_NOTES } from './writeIn.js';

const NO_NOTES = { typed: null, signed: null };

export default function useWriteIn({ sendUserText, wsStatus, turnState, openSession }) {
  const connected = wsStatus === 'ready';
  const [notes, setNotes] = useState(NO_NOTES);
  const [inFlight, setInFlight] = useState(null); // 'typed' | 'signed' | null
  // Refs: read inside handle(), which runs from the socket's message event.
  const flightRef = useRef(null);      // { source, onAccepted, prevAt }
  const waitingRef = useRef(null);     // { text, source, onAccepted }: waits for session.started
  const lastAtRef = useRef(null);      // performance.now() of the last accepted send
  const finalSourceRef = useRef(null); // the source for the next transcript.final

  const setNote = useCallback((source, note) => setNotes((n) => ({ ...n, [source]: note })), []);

  const land = useCallback(() => {
    flightRef.current = null;
    setInFlight(null);
  }, []);

  // Put the message on the socket. Only called with a session open.
  const send = useCallback((text, source, onAccepted) => {
    if (!sendUserText(text.trim())) {
      // The socket closed between the check and the send.
      setNote(source, WRITE_IN_NOTES.sessionFailed);
      land();
      return false;
    }
    const now = performance.now();
    // Counted from now, like the server counts from receipt; undone if refused.
    flightRef.current = { source, onAccepted, prevAt: lastAtRef.current };
    lastAtRef.current = now;
    setInFlight(source);
    setNote(source, null);
    return true;
  }, [sendUserText, setNote, land]);

  /** @returns {boolean} true if sent, or waiting for the session to open. */
  const submit = useCallback((text, source, onAccepted) => {
    if (flightRef.current || waitingRef.current) return false; // one message at a time
    const refusal = checkWriteIn({ text, turnState, lastAcceptedAt: lastAtRef.current, now: performance.now() });
    if (refusal) {
      setNote(source, refusal.note);
      return false;
    }
    if (connected) return send(text, source, onAccepted);
    // No session: wait for one. The effect below sends it on 'ready'.
    waitingRef.current = { text, source, onAccepted };
    setInFlight(source);
    setNote(source, null);
    openSession(); // the page opens a mic-less session, or keeps one already opening
    return true;
  }, [connected, turnState, send, setNote, openSession]);

  const handle = useCallback((msg) => {
    const flight = flightRef.current;
    if (!flight || !msg) return false;
    if (msg.type === 'turn.state' && msg.state === 'listening') {
      finalSourceRef.current = flight.source;
      flight.onAccepted?.();
      land();
      return false; // the page still needs this turn.state
    }
    if (msg.type === 'error' && msg.code === 'BAD_MESSAGE') {
      lastAtRef.current = flight.prevAt;
      setNote(flight.source, msg.message || null);
      land();
      return true;
    }
    return false;
  }, [land, setNote]);

  /** The source of the turn being finalised ('typed', 'signed' or null for speech), once. */
  const takeSource = useCallback(() => {
    const source = finalSourceRef.current;
    finalSourceRef.current = null;
    return source;
  }, []);

  // Follow the session. Runs only when wsStatus CHANGES, so a message that
  // starts waiting while wsStatus is 'disconnected' is not dropped at once:
  // openSession() moves it to 'connecting' first.
  useEffect(() => {
    if (wsStatus === 'connecting' || wsStatus === 'connected') return; // opening: keep waiting
    const waiting = waitingRef.current;
    waitingRef.current = null;
    if (wsStatus === 'ready') {
      // session.started has arrived: send what was waiting for it.
      if (waiting) send(waiting.text, waiting.source, waiting.onAccepted);
      return;
    }
    // 'disconnected' or 'error': the session ended, or never opened.
    // Nothing in flight can be answered any more.
    flightRef.current = null;
    finalSourceRef.current = null;
    lastAtRef.current = null;
    setInFlight(null);
    if (waiting) setNote(waiting.source, WRITE_IN_NOTES.sessionFailed);
  }, [wsStatus, send, setNote]);

  const clearNote = useCallback((source) => setNote(source, null), [setNote]);

  return { submit, handle, takeSource, notes, clearNote, inFlight, connected, turnState };
}
