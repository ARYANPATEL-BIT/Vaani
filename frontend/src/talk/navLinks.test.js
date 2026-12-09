/* global process */
/**
 * navLinks.test.js -- the mock interview is reachable again (it was hidden
 * on dev for a demo, then restored on feat/mock-interview): the rail, the
 * phone bar and the sidebar each link /interview, between Observe and
 * History, and the router has the /interview route.
 *
 * The navs are JSX, which plain node cannot import, so this reads their
 * source and checks the link is there and in that order. The browser check
 * (frontend/scripts/interview-check.mjs) sees them on screen.
 * Run with:
 *   node frontend/src/talk/navLinks.test.js
 */

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const source = (path) => readFileSync(fileURLToPath(new URL(path, import.meta.url)), 'utf8');
// config.js reads Vite's import.meta.env, so node cannot import it: read
// the three paths from its text.
const config = source('../config.js');
const pathOf = (name) => (config.match(new RegExp(`export const ${name} = '([^']+)'`)) ?? [])[1];
const [OBSERVE_PATH, INTERVIEW_PATH, HISTORY_PATH] = ['OBSERVE_PATH', 'INTERVIEW_PATH', 'HISTORY_PATH'].map(pathOf);

assert('the interview page lives at /interview', INTERVIEW_PATH === '/interview');
for (const [name, path] of [['rail', './RailNav.jsx'], ['phone bar', './PhoneNav.jsx'], ['sidebar', '../components/Sidebar.jsx']]) {
  const code = source(path);
  const at = (p) => code.indexOf(`to: ${p}`) >= 0 ? code.indexOf(`to: ${p}`) : code.indexOf(`to={${p}}`);
  const observe = at('OBSERVE_PATH');
  const interview = at('INTERVIEW_PATH');
  const history = at('HISTORY_PATH');
  assert(`${name}: links the interview`, interview >= 0);
  assert(`${name}: between Observe and History`, observe < interview && interview < history);
}
const router = source('../router.jsx');
assert('router: the /interview route is back, lazy-loaded',
  router.includes('path: INTERVIEW_PATH') && router.includes("import('./interview/InterviewPage.jsx')"));
assert('the paths are the config ones', OBSERVE_PATH === '/observe' && HISTORY_PATH === '/history');

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
