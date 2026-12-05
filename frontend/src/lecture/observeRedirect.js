/**
 * observeRedirect.js -- where an old /lecture link goes now.
 *
 * Lecture mode is called "Observe" on screen, and its page moved from
 * /lecture to /observe (router.jsx). Old links and bookmarks still say
 * /lecture, and the page picks its screen from the query string
 * (?new=1, ?id=<id>, LecturePage.jsx), so the redirect must keep that
 * query, and any #fragment, or "open this lecture" would land on the list.
 *
 * A plain function of a URL string, so node can test it
 * (observeRedirect.test.js); router.jsx calls it from the /lecture loader.
 * `to` is the new path (OBSERVE_PATH in config.js); it is passed in because
 * config.js reads Vite's import.meta.env, which plain node does not have.
 */

export function observeRedirect(url, to) {
  const { search, hash } = new URL(url);
  return `${to}${search}${hash}`;
}
