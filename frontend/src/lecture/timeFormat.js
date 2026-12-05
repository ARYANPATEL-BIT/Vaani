/**
 * timeFormat.js -- turn numbers from the lecture report into text.
 * Pure functions: no browser, no React, so a node script can test them.
 */

/** Milliseconds from the start of the recording -> "03:07" or "1:02:03".
 *  Minutes always have two digits, as in the design ("08:42"). */
export function formatTimestamp(ms) {
  const total = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, '0');
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${ss}`;
  return `${String(m).padStart(2, '0')}:${ss}`;
}

/** Minutes (a float from the report) -> "12.5 min". One decimal, no "12.0".
 *  Over 90 minutes a number of minutes is hard to read, so it becomes hours
 *  and whole minutes: 130 -> "2 h 10 min", 120 -> "2 h". */
export function formatMinutes(minutes) {
  const value = Math.round((Number(minutes) || 0) * 10) / 10;
  if (value <= 90) return `${value} min`;
  const whole = Math.round(value);
  const h = Math.floor(whole / 60);
  const m = whole % 60;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

/** A pause's length: 25 -> "25 s", 85 -> "1 min 25 s", 120 -> "2 min". */
export function formatSeconds(seconds) {
  const total = Math.round(Number(seconds) || 0);
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (m === 0) return `${s} s`;
  return s === 0 ? `${m} min` : `${m} min ${s} s`;
}

/** The recorder's big clock: whole seconds -> "05:07" or "1:05:07". */
export function formatClock(seconds) {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const mm = String(Math.floor((total % 3600) / 60)).padStart(2, '0');
  const ss = String(total % 60).padStart(2, '0');
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** A server time (ISO 8601) -> "3 Dec 2026, 10:00", in the browser's own
 *  time zone. */
export function formatWhen(iso) {
  return new Date(iso).toLocaleString('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

/** A server time (ISO 8601) -> "10:00". */
export function formatHourMinute(iso) {
  return new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}
