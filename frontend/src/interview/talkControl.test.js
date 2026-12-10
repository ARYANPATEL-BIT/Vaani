/* global process */
/**
 * talkControl.test.js -- click-to-talk (talkControl.js) on the REAL press
 * state machine (ptt/pttPress.js), with a fake worklet, a fake mic level
 * and a fake clock. No React, no browser. Run with:
 *   node frontend/src/interview/talkControl.test.js
 *
 * Covers: the toggle (idle -> recording -> sending -> idle); the auto-split
 * at the cutoff and at a quiet moment, with every frame on the wire in
 * order (ptt.end, ptt.start back to back, nothing lost); a send click
 * during a split; next / finish / end while recording (sent only after
 * ptt.end); a socket drop while recording; the timer; and talk mode's
 * press unchanged (a press that never splits sends what it always sent).
 */

import { createPttPress, PRESS_STATES } from '../ptt/pttPress.js';
import { clock, createTalkControl } from './talkControl.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const LIMITS = { splitAtMs: 25_000, quietFromMs: 20_000, quietMs: 300, quietLevel: 0.01 };

/**
 * A press wired as useAudioCapture wires it, and a control wired as
 * useInterviewSession wires it. `wire` is everything sent, in order:
 * 'ptt.start', 'ptt.end', 'cmd:<name>', and the frames ('f1', 'p' for a
 * flushed partial frame). The worklet's flush answer comes when the test
 * says (answer()), as it does from the real audio thread. Press changes
 * reach the control AFTER the action that made them (settle()), as a React
 * effect delivers them in the page: pttPress announces a change before it
 * sends ptt.end, and the page's effect runs later.
 */
function rig() {
  const wire = [];
  let t = 0;
  let level = 0.2;
  let flushes = 0;
  let frameNo = 0;
  const timers = [];
  const changes = [];
  const queue = []; // press changes not yet delivered to the control
  let control = null;
  function settle() {
    while (queue.length) {
      const s = queue.shift();
      changes.push(s);
      const sent = control.onPress(s);
      if (sent) changes.push(`sent:${sent}`);
    }
  }
  const press = createPttPress({
    send: (m) => wire.push(m.type),
    requestLastFrame: () => { flushes += 1; },
    fallbackMs: 300,
    onChange: (s) => queue.push(s),
    setTimer: (fn) => { timers.push(fn); return timers.length; },
    clearTimer: () => {},
    warn: () => {},
  });
  control = createTalkControl({
    press: { start: () => press.start(), stop: () => press.stop(), split: () => press.split() },
    sendCommand: (name) => { wire.push(`cmd:${name}`); return true; },
    readLevel: () => level,
    now: () => t,
    limits: LIMITS,
  });
  return {
    wire, press, changes,
    control: {
      get recording() { return control.recording; },
      toggle() { control.toggle(); settle(); },
      command(name) { const sent = control.command(name); settle(); return sent; },
      tick() { return control.tick(); },
      dropped() { control.dropped(); },
    },
    get flushes() { return flushes; },
    frame() { frameNo += 1; if (press.sendsFrames()) wire.push(`f${frameNo}`); },
    answer() { if (press.sendsFrames()) wire.push('p'); press.lastFrameSent(); settle(); },
    // Move the clock in ticks of `step` ms, a mic frame and a tick each.
    run(ms, step = 100) { for (let i = 0; i < ms / step; i += 1) { t += step; this.frame(); control.tick(); settle(); } },
    setLevel(v) { level = v; },
    fireTimer() { timers.at(-1)(); settle(); },
    get now() { return t; },
  };
}

// --- the toggle ---
{
  const r = rig();
  r.control.toggle();
  assert('click: recording (ptt.start, the press holding)', r.control.recording && r.press.state === PRESS_STATES.HOLDING
    && r.wire.join() === 'ptt.start');
  r.frame(); r.frame();
  r.control.toggle();
  assert('click again: sending (the press stopping, frames still flow, no ptt.end yet)',
    r.press.state === PRESS_STATES.STOPPING && !r.control.recording && !r.wire.includes('ptt.end'));
  r.frame();
  r.answer();
  assert('the last frame handed over: ptt.end after every frame, then idle',
    r.wire.join() === 'ptt.start,f1,f2,f3,p,ptt.end' && r.press.state === PRESS_STATES.IDLE);
  r.frame();
  assert('idle: no frame is sent', r.wire.length === 6);
}

// --- the auto-split ---
{
  const r = rig();
  r.control.toggle();
  r.run(24_900); // loud all along: no quiet moment
  assert('no split before the cutoff', r.flushes === 0);
  r.run(100);
  assert('at 25 s with no quiet moment: a split (last frame asked for), still holding',
    r.flushes === 1 && r.press.state === PRESS_STATES.HOLDING && r.control.recording);
  r.frame(); // a frame between the request and the worklet's answer
  r.answer();
  r.frame();
  const end = r.wire.indexOf('ptt.end');
  assert('the split on the wire: ..., frames, the partial frame, ptt.end, ptt.start, the next frame',
    r.wire.slice(end - 2, end + 3).join() === 'f251,p,ptt.end,ptt.start,f252');
  const frames = r.wire.filter((w) => /^f\d+$/.test(w)).map((w) => Number(w.slice(1)));
  assert('no frame lost: every frame number from the first to the last is on the wire, in order',
    frames.every((n, i) => n === i + 1));
  assert('the press never left holding: the page stays "recording", no idle step',
    !r.changes.includes(PRESS_STATES.IDLE) && !r.changes.includes(PRESS_STATES.STOPPING));
  r.run(24_900);
  assert('the next piece counts from the split: no second split before another 25 s', r.flushes === 1);
  assert('the timer counts from the click, across the split', clock(r.control.tick()) === '0:49');
}
{
  const r = rig();
  r.control.toggle();
  r.setLevel(0.001); // quiet from the start
  r.run(19_900);
  assert('a quiet stretch before 20 s does not split', r.flushes === 0);
  r.run(300);
  assert('quiet readings at 20.0, 20.1 and 20.2 s (200 ms apart): not yet', r.flushes === 0);
  r.run(100);
  assert('quiet for 300 ms after 20 s: a split at the quiet moment', r.flushes === 1);
}
{
  const r = rig();
  r.control.toggle();
  r.run(20_000);
  r.setLevel(0.001); r.run(200);
  r.setLevel(0.2); r.run(100); // a word: the quiet stretch starts again
  r.setLevel(0.001); r.run(300);
  assert('two short pauses (quiet readings 100-200 ms apart) are not a quiet moment', r.flushes === 0);
  r.run(100);
  assert('quiet readings 300 ms apart are', r.flushes === 1);
}
{
  // A send click while a split's answer is still coming.
  const r = rig();
  r.control.toggle();
  r.run(25_000);
  r.control.toggle();
  r.answer();
  assert('send during a split: the split\'s answer ends the press, no new press opens',
    r.wire.filter((w) => w === 'ptt.start').length === 1 && r.wire.at(-1) === 'ptt.end'
    && r.press.state === PRESS_STATES.IDLE && r.flushes === 1);
}
{
  // The worklet never answers a split (a stalled audio thread).
  const r = rig();
  r.control.toggle();
  r.run(25_000);
  r.press.split(); // a second split while one is out: ignored
  assert('a second split while one is out does nothing', r.flushes === 1);
  r.fireTimer(); // the fallback, PTT_END_FALLBACK_MS later
  assert('no answer from the worklet: the fallback splits anyway (ptt.end, ptt.start), still holding',
    r.wire.slice(-2).join() === 'ptt.end,ptt.start' && r.press.state === PRESS_STATES.HOLDING);
}

// --- a button while recording ---
for (const name of ['next', 'end']) {
  const r = rig();
  r.control.toggle();
  r.frame();
  const sentNow = r.control.command(name);
  assert(`${name} while recording: not sent yet, the recording is being sent (stopping)`,
    !sentNow && r.press.state === PRESS_STATES.STOPPING && !r.wire.includes(`cmd:${name}`));
  r.answer();
  assert(`${name} goes out right after ptt.end (the server then holds it until the piece lands)`,
    r.wire.slice(-2).join() === `ptt.end,cmd:${name}` && r.changes.includes(`sent:${name}`));
}
{
  const r = rig();
  r.control.toggle();
  r.control.toggle(); // sent; stopping
  const sent = r.control.command('next');
  r.answer();
  assert('a button while the press is still stopping also waits for ptt.end',
    !sent && r.wire.slice(-2).join() === 'ptt.end,cmd:next');
  assert('a button when idle goes out at once', r.control.command('hint') && r.wire.at(-1) === 'cmd:hint');
}

// --- a socket drop while recording ---
{
  const r = rig();
  r.control.toggle();
  r.control.command('next'); // waiting for the recording to be sent
  r.control.dropped();
  r.press.reset(); // useAudioCapture's onclose
  assert('a drop: not recording, and the waiting button is never sent',
    !r.control.recording && !r.wire.includes('cmd:next') && r.press.state === PRESS_STATES.IDLE);
  assert('and no tick runs a split after it', r.control.tick() === 0 && r.flushes === 1);
}

// --- talk mode's press, unchanged ---
{
  // Exactly the sequence talk mode drives (start, frames, stop, answer), on
  // a press that never splits: the same messages as before split() existed.
  const wire = [];
  const press = createPttPress({
    send: (m) => wire.push(m.type), requestLastFrame: () => wire.push('flush'), fallbackMs: 300,
    setTimer: () => 1, clearTimer: () => {}, warn: () => {},
  });
  press.start(); wire.push('f1'); press.stop(); wire.push('f2'); press.lastFrameSent();
  press.start(); press.start(); press.stop(); press.stop(); press.lastFrameSent(); press.lastFrameSent();
  assert('talk mode: start, frames, stop, last frame -> ptt.start, flush, ptt.end; repeats ignored',
    wire.join() === 'ptt.start,f1,flush,f2,ptt.end,ptt.start,flush,ptt.end');
}

assert('the timer reads m:ss', clock(0) === '0:00' && clock(7_400) === '0:07' && clock(83_000) === '1:23');

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
