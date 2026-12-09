/* global process */
// pdf-check.mjs -- print the REAL report print view to a PDF and check that
// its text keeps the spaces between words.
//
// Why: a real report saved with "Download (PDF)" read "SYSTEMDESIGN" and
// "IPaddresses" when its text was copied out. This script reproduces that
// path without a backend or a sign-in:
//   1. Vite's dev server serves the app (the same code `npm run dev` serves).
//      A small plugin answers the two calls the print view makes:
//      GET /auth/me (sign-in is "off": nobody) and GET /api/lectures/<id>
//      (a stored report, docs/findings/lecture-mode/report_v3_notes_20261206.json,
//      with its first topic renamed "System Design" and a note point about
//      "IP addresses", the words that lost their spaces).
//   2. Headless Chrome opens each of the two print views,
//      /observe?id=pdfcheck&print=notes (study notes) and &print=review
//      (educator review), and prints it to a PDF (--print-to-pdf), exactly
//      what the print dialog's "Save as PDF" does.
//   3. pdftotext (poppler) extracts the PDF's text in -raw mode, which
//      finds word breaks from where the letters sit, like many copy, search
//      and screen-reader tools. That mode glued the real report's words.
//   4. The check: the text holds "System Design" and "IP addresses" with
//      their spaces (case ignored: headings are drawn in capitals by CSS).
//
// Run with:  npm run check:pdf   (from frontend/)
// Needs Chrome and pdftotext. Their paths come from the environment:
//   CHROME_PATH     default: Chrome's usual Windows install path
//   PDFTOTEXT_PATH  default: "pdftotext" on the PATH (Git for Windows has it)
// Not part of `npm test`: those tests need nothing but Node.

import { execFile } from 'node:child_process';
import { mkdtemp, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { createServer } from 'vite';

const run = promisify(execFile);
const CHROME = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PDFTOTEXT = process.env.PDFTOTEXT_PATH || 'pdftotext';
const ROOT = fileURLToPath(new URL('..', import.meta.url));
const REPORT = fileURLToPath(new URL('../../docs/findings/lecture-mode/report_v3_notes_20261206.json', import.meta.url));
// Must hold the spaces once printed, per PDF. Compared without case. The
// note point is in the study notes, the delivery section in the review.
const EXPECTED = {
  notes: ['System Design', 'IP addresses'],
  review: ['System Design', 'Delivery (measured)'],
};

async function lectureFixture() {
  // The first topic's name, everywhere the report repeats it.
  const report = JSON.parse((await readFile(REPORT, 'utf8')).replaceAll("Newton's first law", 'System Design'));
  report.notes.detailed[0].sections[0].points.push('Every computer on a network has IP addresses.');
  // The stored report predates the delivery section; these are the kind of
  // lines lectures/delivery.py writes.
  report.measured.delivery = { lines: ['Pace 131 wpm over the session.', 'Loudness median -24.1 dBFS.'] };
  return {
    id: 'pdfcheck', title: 'System Design', subject: 'System Design', audience: 'final year students',
    purpose: 'classroom', expectations: '', report_language: 'en', status: 'ready',
    scheduled_start: '2026-12-05T10:00:00+05:30', scheduled_end: '2026-12-05T11:00:00+05:30',
    recording_started_at: '2026-12-05T10:00:00+05:30', created_at: '2026-12-05T09:00:00+00:00',
    topics: [], chunks: { queued: 0, done: 1, failed: 0 }, report,
  };
}

function fixturePlugin(lecture) {
  return {
    name: 'pdf-check-fixture',
    // The print view calls window.print() once drawn. Headless Chrome is
    // already printing (--print-to-pdf) and quits without a file if the page
    // opens a print of its own, so this page gets a window.print that does
    // nothing. Only here: the app is unchanged.
    transformIndexHtml: (html) => html.replace('<head>', '<head><script>window.print = () => {};</script>'),
    configureServer(server) {
      // Added before Vite's own middlewares, so these answer before the proxy.
      server.middlewares.use((req, res, next) => {
        const send = (body) => { res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify(body)); };
        if (req.url.startsWith('/auth/me')) return send({ email: null, name: null });
        if (req.url.startsWith('/api/lectures/pdfcheck')) return send(lecture);
        return next();
      });
    },
  };
}

const server = await createServer({
  root: ROOT,
  logLevel: 'silent',
  plugins: [fixturePlugin(await lectureFixture())],
  server: { port: 0, strictPort: false },
});
const texts = {};
try {
  await server.listen();
  const out = await mkdtemp(join(tmpdir(), 'vaani-pdf-'));
  for (const kind of Object.keys(EXPECTED)) {
    const url = `${server.resolvedUrls.local[0]}observe?id=pdfcheck&print=${kind}`;
    const pdf = join(out, `${kind}.pdf`);
    // --virtual-time-budget: Chrome runs the page's timers and fetches for
    // up to this long (virtual time) before printing, so the report has loaded.
    await run(CHROME, [
      '--headless=new', '--disable-gpu', '--no-first-run', '--no-pdf-header-footer',
      `--user-data-dir=${join(out, `profile-${kind}`)}`, '--virtual-time-budget=20000',
      `--print-to-pdf=${pdf}`, url,
    ], { timeout: 120_000 });
    // -raw: the text in the order it was drawn, word breaks found from where
    // the letters sit. The strict reading: the real report's glued words
    // ("SYSTEMDESIGN") showed up in this mode, not in pdftotext's default one.
    await run(PDFTOTEXT, ['-raw', '-enc', 'UTF-8', pdf, join(out, `${kind}.txt`)]);
    texts[kind] = await readFile(join(out, `${kind}.txt`), 'utf8');
    console.log(`PDF: ${pdf}`);
  }
} finally {
  await server.close();
}

let failed = 0;
for (const [kind, expected] of Object.entries(EXPECTED)) {
  const flat = texts[kind].replace(/\s+/g, ' ').toLowerCase();
  for (const words of expected) {
    const ok = flat.includes(words.toLowerCase());
    if (!ok) failed += 1;
    console.log(`  ${ok ? 'ok  ' : 'FAIL'} ${kind}: the PDF text holds "${words}" with its spaces`);
  }
  const glued = expected.filter((w) => flat.includes(w.replace(/[\s()]/g, '').toLowerCase()));
  console.log(`  ${kind}: glued forms found: ${glued.length ? glued.join(', ') : 'none'}`);
}
process.exit(failed ? 1 : 0);
