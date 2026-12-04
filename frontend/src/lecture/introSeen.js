/**
 * introSeen.js -- the ONE place that knows whether a user has seen the
 * lecture intro. Nothing else reads or writes it.
 *
 * Today it lives in this browser's localStorage, one key per user:
 *   vaani.lectureIntroSeen.<email>   signed in with Google
 *   vaani.lectureIntroSeen.local     auth is off on the server (no email)
 *
 * Both functions take `me`, what the sign-in gate returned ({email, name}).
 * That is on purpose: if the server later keeps a "seen" flag per account
 * (once on every device), /auth/me can carry it in `me`, hasSeenIntro reads
 * it from there and markIntroSeen sends it to the server. The callers
 * (LecturePage.jsx) do not change.
 *
 * getStorage is a function, not the storage, as in theme/theme.js: in some
 * browsers merely reading window.localStorage throws when site data is
 * blocked, and that read has to happen inside the try.
 */

const PREFIX = 'vaani.lectureIntroSeen.';

/** The storage key for this user. */
export function introKey(me) {
  return PREFIX + (me && me.email ? me.email : 'local');
}

/**
 * True if this user has seen the intro. If storage cannot be read we answer
 * true: we could not save "seen" either, so the intro would otherwise play
 * on every single visit.
 */
export function hasSeenIntro(me, getStorage = () => window.localStorage) {
  try {
    return getStorage().getItem(introKey(me)) === '1';
  } catch {
    return true;
  }
}

/** Remember that this user has seen it. If storage throws, nothing is saved. */
export function markIntroSeen(me, getStorage = () => window.localStorage) {
  try {
    getStorage().setItem(introKey(me), '1');
  } catch {
    // Nothing to do: the intro has played; it is just not remembered.
  }
}
