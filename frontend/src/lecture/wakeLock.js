/**
 * wakeLock.js -- keep the screen on while a lecture is being recorded.
 *
 * A phone or laptop that dims and locks its screen may also pause the page,
 * and a paused page stops recording. The Screen Wake Lock API asks the
 * browser not to do that: navigator.wakeLock.request('screen') returns a
 * "sentinel" that holds the lock until it is released.
 *
 * Two rules of the API shape this file:
 *   - The browser drops the lock by itself whenever the tab is hidden. So
 *     when the tab becomes visible again, we ask for it again.
 *   - Some browsers do not have the API at all. Then the recorder shows
 *     "Keep this screen on" instead (RecorderPanel.jsx).
 *
 * Plain JS with the navigator and document passed in, so a Node test can
 * use fakes (lecture.test.js).
 */

/** True if this browser can hold a screen wake lock. */
export function isWakeLockSupported(nav) {
  return Boolean(nav && nav.wakeLock && typeof nav.wakeLock.request === 'function');
}

/**
 * Hold the lock until stop() is called, taking it again each time the tab
 * becomes visible. A refused request (battery saver, for example) is not an
 * error for the recording: it only means the screen may dim.
 *
 * @returns {{ stop: () => void }}
 */
export function keepAwake(nav, doc) {
  let sentinel = null;
  let stopped = false;

  const take = async () => {
    if (stopped || doc.visibilityState !== 'visible') return;
    try {
      const s = await nav.wakeLock.request('screen');
      if (stopped) s.release(); // stopped while the request was pending
      else sentinel = s;
    } catch {
      sentinel = null; // refused: carry on without it
    }
  };
  const onVisible = () => { if (doc.visibilityState === 'visible') take(); };

  doc.addEventListener('visibilitychange', onVisible);
  take();

  return {
    stop() {
      stopped = true;
      doc.removeEventListener('visibilitychange', onVisible);
      if (sentinel) sentinel.release().catch?.(() => {});
      sentinel = null;
    },
  };
}
