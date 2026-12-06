/* global process */
/**
 * talkPage.test.js -- with the Sign panel removed, /talk still renders, the
 * typed message box is on it, and a typed message is sent as user.text.
 *
 * No browser here, so two tricks, both with what is already installed:
 *   1. The page is JSX, which Node cannot run. Vite's own dev server, in
 *      "middleware mode" (no port is opened), compiles it for us:
 *      ssrLoadModule() returns the module as Node can use it.
 *   2. react-dom/server renders it to an HTML string. Effects never run on
 *      the server, so no microphone, socket or AudioContext is touched.
 * For the send, useWriteIn runs inside a tiny component rendered the same
 * way; its submit() is then called by hand. A state update after a server
 * render is a no-op, so only the call to sendUserText is observed.
 *
 * Run with:  node frontend/src/talk/talkPage.test.js
 */

import { createElement } from 'react';
import { renderToString } from 'react-dom/server';
import { createStaticHandler, createStaticRouter, StaticRouterProvider } from 'react-router-dom';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';
import useWriteIn from './useWriteIn.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// --- 1. The page renders ---------------------------------------------------
// The one browser value the page reads WHILE rendering: the theme
// (useInkMode.js reads <html data-theme>). Everything else is in effects.
globalThis.document = { documentElement: { dataset: {} } };
const vite = await createServer({
  root: fileURLToPath(new URL('../..', import.meta.url)),
  server: { middlewareMode: true },
  appType: 'custom',
  logLevel: 'silent',
});
let html;
try {
  const { default: StudioPage } = await vite.ssrLoadModule('/src/talk/StudioPage.jsx');
  // A data router, like router.jsx's: the rail reads the sign-in loader's
  // answer (useLoaderData). Here the loader says nobody is signed in, which
  // is what the real one returns with sign-in turned off.
  const handler = createStaticHandler([{ path: '/talk', loader: () => null, Component: StudioPage }]);
  const context = await handler.query(new Request('http://localhost/talk'));
  const router = createStaticRouter(handler.dataRoutes, context);
  html = renderToString(createElement(StaticRouterProvider, { router, context }));
} finally {
  await vite.close();
}

console.log('StudioPage renders');
assert('renders some HTML', html.length > 1000);
assert('the typed message box is there (wide)', html.includes('id="write-in"'));
assert('... and on a phone', html.includes('id="write-in-phone"'));
assert('the Talk button is there', html.includes('id="connect-btn"'));
assert('no Sign button', !/>Sign(?: · on)?</.test(html) && !html.includes('tk-sign-btn'));
assert('no camera or signing text', !/camera|signing|signed/i.test(html));

// --- 2. A typed message is sent as user.text -------------------------------
function captureWriteIn(props) {
  let api = null;
  function Probe() {
    api = useWriteIn(props);
    return null;
  }
  renderToString(createElement(Probe));
  return api;
}

console.log('useWriteIn sends typed text');
const sent = [];
let opened = 0;
let writeIn = captureWriteIn({
  sendUserText: (text) => { sent.push(text); return true; },
  wsStatus: 'ready', turnState: 'idle', openSession: () => { opened += 1; },
});
assert('submit returns true', writeIn.submit('  Namaste, kaise ho?  ', 'typed') === true);
assert('sent once, trimmed', sent.length === 1 && sent[0] === 'Namaste, kaise ho?');
assert('no new session opened', opened === 0);

// No session open: the message waits and the page is asked to open one.
sent.length = 0;
writeIn = captureWriteIn({
  sendUserText: (text) => { sent.push(text); return true; },
  wsStatus: 'disconnected', turnState: 'idle', openSession: () => { opened += 1; },
});
assert('no session: submit accepted', writeIn.submit('hello', 'typed') === true);
assert('... the page is asked to open a session', opened === 1);
assert('... nothing sent before session.started', sent.length === 0);

// The page's own check still refuses an empty message (a fresh hook: the
// one above is busy with its waiting message).
sent.length = 0;
writeIn = captureWriteIn({
  sendUserText: (text) => { sent.push(text); return true; },
  wsStatus: 'ready', turnState: 'idle', openSession: () => { opened += 1; },
});
assert('empty text is not sent', writeIn.submit('   ', 'typed') === false && sent.length === 0);

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
