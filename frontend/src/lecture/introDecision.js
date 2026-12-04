/**
 * introDecision.js -- does the first-visit intro on /lecture play?
 * A pure function of four facts, so node can test every case
 * (lectureIntro.test.js). The rules are docs/design/lecture-intro.md, "Rules".
 *
 *   "play"  the full 4.5 s animation
 *   "fade"  reduced motion asked for: the page only fades in (and the intro
 *           counts as seen)
 *   "none"  the page opens as it always does
 *
 * @param {object}  facts
 * @param {boolean} facts.signedIn      the sign-in gate let this visitor in
 * @param {string}  facts.search        the address bar's query, e.g. "?id=3"
 * @param {boolean} facts.seen          this user has already seen it
 * @param {boolean} facts.reducedMotion prefers-reduced-motion: reduce
 * @returns {"play" | "fade" | "none"}
 */
export function shouldPlayIntro({ signedIn, search, seen, reducedMotion }) {
  if (!signedIn) return 'none';
  // Only on the lecture list: never on a direct link to one lecture or to
  // the new-lecture form (rule 1).
  const params = new URLSearchParams(search);
  if (params.has('id') || params.has('new')) return 'none';
  if (seen) return 'none';
  return reducedMotion ? 'fade' : 'play';
}
