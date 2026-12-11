/**
 * pttPress.js — one push-to-talk press, as a small state machine
 * (docs/contracts.md §2.8).
 *
 * A press goes idle -> holding -> stopping -> idle:
 * - start(): idle -> holding. Sends ptt.start. Mic frames may now be sent.
 * - stop(): holding -> stopping. Asks the AudioWorklet for its last, partial
 *   frame. Frames still flow: they are the end of the user's speech.
 * - lastFrameSent(): stopping -> idle. The worklet has handed over its last
 *   frame, so every frame of the press is already on the socket; only now is
 *   ptt.end sent. Frames on one WebSocket arrive in the order they were sent,
 *   so the server gets the whole press before ptt.end.
 *
 * Anything else is ignored: speak while holding or stopping (a held key
 * repeats its keydown), stop while idle.
 *
 * FALLBACK: if the worklet's answer has not come `fallbackMs` after stop
 * (for example, the audio thread is stalled), ptt.end is sent anyway with a
 * warning, so a press can never stay open until the server's 30 s cap.
 *
 * SPLIT (the mock interview's long answers, interview/talkControl.js; talk
 * mode never calls it): split() asks the worklet for its last frame like
 * stop(), but the state STAYS holding. When the answer comes, ptt.end and
 * ptt.start go out back to back, in the same message handler, so the very
 * next frame already belongs to the new press: no frame is lost. A stop()
 * during a split turns it into a plain stop: the split's own answer ends
 * the press.
 *
 * No React and no browser APIs here, so node can test it (pttPress.test.js).
 * The timer functions are passed in for the same reason.
 */

export const PRESS_STATES = {
  IDLE: 'idle',
  HOLDING: 'holding',
  STOPPING: 'stopping',
};

/**
 * @param {object} deps
 * @param {function(object): void} deps.send - sends one JSON control message.
 * @param {function(): void} deps.requestLastFrame - asks the worklet for its last frame.
 * @param {number} deps.fallbackMs - how long to wait for the worklet's answer.
 * @param {function(string): void} [deps.onChange] - hears every state change.
 * @param {function} [deps.setTimer] - setTimeout, or a fake in tests.
 * @param {function} [deps.clearTimer] - clearTimeout, or a fake in tests.
 * @param {function(string): void} [deps.warn] - console.warn, or a fake in tests.
 */
export function createPttPress({
  send,
  requestLastFrame,
  fallbackMs,
  onChange = () => {},
  setTimer = (fn, ms) => setTimeout(fn, ms),
  clearTimer = (id) => clearTimeout(id),
  warn = (text) => console.warn(text),
}) {
  let state = PRESS_STATES.IDLE;
  let timer = null;
  let splitting = false; // a split's last-frame request is out

  function moveTo(next) {
    state = next;
    onChange(next);
  }

  // A split's end: this press closes and the next opens, no frame between.
  function restart() {
    timer = null;
    splitting = false;
    send({ type: 'ptt.end' });
    send({ type: 'ptt.start' });
  }

  // The one place ptt.end is sent: from the worklet's answer or the fallback.
  function end() {
    timer = null;
    moveTo(PRESS_STATES.IDLE);
    send({ type: 'ptt.end' });
  }

  return {
    get state() {
      return state;
    },

    /** True while mic frames belong to a press: holding, and while stopping. */
    sendsFrames() {
      return state !== PRESS_STATES.IDLE;
    },

    /** Speak pressed. Returns true if a press opened. */
    start() {
      if (state !== PRESS_STATES.IDLE) return false;
      // State BEFORE the send: a frame handled right after must already pass.
      moveTo(PRESS_STATES.HOLDING);
      send({ type: 'ptt.start' });
      return true;
    },

    /** Stop pressed. Returns true if the press began to close. */
    stop() {
      if (state !== PRESS_STATES.HOLDING) return false;
      if (splitting) {
        // The split's last-frame request is already out: its answer ends
        // the press. No second request, no restart.
        splitting = false;
        clearTimer(timer);
        moveTo(PRESS_STATES.STOPPING);
        timer = setTimer(() => {
          warn(`[pttPress] no last-frame answer from the worklet after ${fallbackMs} ms; sending ptt.end anyway`);
          end();
        }, fallbackMs);
        return true;
      }
      moveTo(PRESS_STATES.STOPPING);
      requestLastFrame();
      timer = setTimer(() => {
        warn(`[pttPress] no last-frame answer from the worklet after ${fallbackMs} ms; sending ptt.end anyway`);
        end();
      }, fallbackMs);
      return true;
    },

    /** End this press and open the next with no gap (module doc, SPLIT).
     *  Returns true if a split began. */
    split() {
      if (state !== PRESS_STATES.HOLDING || splitting) return false;
      splitting = true;
      requestLastFrame();
      timer = setTimer(() => {
        warn(`[pttPress] no last-frame answer from the worklet after ${fallbackMs} ms; splitting anyway`);
        restart();
      }, fallbackMs);
      return true;
    },

    /** The worklet's answer: its last frame has been handed over. */
    lastFrameSent() {
      if (splitting) {
        clearTimer(timer);
        restart();
        return;
      }
      // Late, after the fallback already ended the press: nothing to do.
      if (state !== PRESS_STATES.STOPPING) return;
      clearTimer(timer);
      end();
    },

    /** Session over: drop the press without sending anything. */
    reset() {
      if (timer !== null) clearTimer(timer);
      timer = null;
      splitting = false;
      if (state !== PRESS_STATES.IDLE) moveTo(PRESS_STATES.IDLE);
    },
  };
}
