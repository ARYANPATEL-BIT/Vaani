/* global process */
// interview-check.mjs -- the mock interview in a real (headless) browser.
//
//   a. desktop, light, TYPED: pick the synthetic lecture, settings, planned
//      (no question list), the session to the end, results; the Markdown
//      download; the PDF (page.pdf, read back with pdftotext: the report is
//      there, no error text); the history tab opens the results.
//   b. 390 px phone, dark, VOICE: Chrome's fake microphone plays an English
//      wav; push to talk by mouse and by the space bar; local faster-whisper
//      transcribes (no Groq). Checks the screens, not the score.
//   c. every page: no console errors; the interview link in the rail, the
//      phone bar and the sidebar.
// Screenshots: docs/findings/interview/interview-*.png (synthetic lecture only).
//
// Needs: backend/scripts/interview_server.py (a temp database with only the
// synthetic lecture, port 8766, cap 4 model requests), this app's Vite on
// 5174, Playwright from an npx cache (PLAYWRIGHT_DIR; NOT a dependency),
// Chrome's bundled Chromium, pdftotext (PDFTOTEXT_PATH; Git for Windows has
// it). Run:  PLAYWRIGHT_DIR=<...>/node_modules/playwright node scripts/interview-check.mjs
// Resume: ... interview-check.mjs --reuse <folder> --resume <interview id> --cap 2
//   serves a database an earlier run kept and only opens that interview's
//   results at 390 px dark (pressing "Score again" if its scoring failed);
//   --pdf <interview id> also checks that (scored) interview's PDF.

import { execFileSync, spawn } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const BACKEND = fileURLToPath(new URL('../../backend', import.meta.url));
const SHOTS = fileURLToPath(new URL('../../docs/findings/interview', import.meta.url));
const WAV = join(BACKEND, 'tests/fixtures/speech_16k_mono.wav');
const PDFTOTEXT = process.env.PDFTOTEXT_PATH || 'pdftotext';
const BASE = 'http://127.0.0.1:5174';
// Error text that must never be on paper. ("Not scored" is NOT one: it is a
// real report label, e.g. a skipped question's key points.)
const NEVER = ['ERROR', 'FAILED', 'OUTDATED', 'TRACEBACK', 'SCORE AGAIN'];
const arg = (name) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const { chromium } = createRequire(join(process.env.PLAYWRIGHT_DIR, 'package.json'))('playwright');

const results = [];
let failures = 0;
const ascii = (s) => String(s).replace(/[^\x20-\x7e]/g, '?');
function check(name, ok, extra = '') {
  if (!ok) failures += 1;
  results.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${extra ? ` (${ascii(extra)})` : ''}`);
}

function startBackend() {
  const extra = arg('--reuse') ? ['--reuse', arg('--reuse')] : [];
  const server = spawn('uv', ['run', '--no-sync', 'python', 'scripts/interview_server.py', '--port', '8766',
    '--cap', arg('--cap') ?? '4', ...extra], { cwd: BACKEND, stdio: ['pipe', 'pipe', 'inherit'] });
  let out = '';
  const ready = new Promise((resolve, reject) => {
    server.stdout.on('data', (d) => {
      out += d.toString();
      const m = out.match(/READY (\d+) (\w+)/);
      if (m) resolve();
    });
    server.on('exit', () => reject(new Error('the backend exited before it was ready')));
  });
  const stop = () => new Promise((resolve) => {
    server.on('exit', () => resolve((out.match(/REQUESTS .*/) || ['REQUESTS unknown'])[0]));
    server.stdin.write('stop\n');
  });
  return { ready, stop };
}

function watch(page, errors) {
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(String(e)));
}

/** Pick the synthetic lecture, choose the settings, create, wait for the plan. */
async function setUp(page, { input, tag }) {
  await page.goto(`${BASE}/interview`, { waitUntil: 'networkidle' });
  await page.locator('.iv-pick-row', { hasText: 'Newton (synthetic)' }).locator('input').check();
  await page.screenshot({ path: `${SHOTS}/interview-pick-${tag}.png` });
  await page.getByRole('button', { name: /Next: settings/ }).click();
  await page.locator('#iv-count').fill('5');
  await page.getByRole('group', { name: 'You will answer in' }).getByRole('button', { name: 'English' }).click();
  await page.getByRole('group', { name: 'Answer by' }).getByRole('button', { name: input }).click();
  await page.screenshot({ path: `${SHOTS}/interview-settings-${tag}.png` });
  await page.getByRole('button', { name: 'Create interview' }).click();
  await page.getByText('Questions ready').first().waitFor({ timeout: 180000 });
  const main = await page.locator('main').innerText();
  check(`${tag}: planned shows the count and Start, no question list`,
    /\d+ questions? planned/i.test(main) && !main.includes('?') && await page.getByRole('button', { name: 'Start the interview' }).isVisible(),
    main.split('\n').slice(0, 4).join(' | '));
  await page.screenshot({ path: `${SHOTS}/interview-planned-${tag}.png` });
  await page.getByRole('button', { name: 'Start the interview' }).click();
  const label = page.getByText(/question 1 of \d+/i);
  await label.waitFor({ timeout: 60000 });
  return Number((await label.textContent()).match(/of (\d+)/i)[1]);
}

const nextButton = (page) => page.locator('.iv-controls').getByRole('button', { name: /^(Next|Finish)$/ });
async function waitReady(page) {
  await page.waitForFunction(() => document.querySelector('.iv-phase')?.textContent === 'Your turn', null, { timeout: 120000 });
}
// The server takes typed pieces at least [gateway] min_text_interval_ms
// (1000 ms) apart and refuses one sent sooner; a student types slower.
const typeGap = (page) => page.waitForTimeout(1100);
async function soFar(page) { return (await page.locator('.iv-so-far p').textContent()).trim(); }

/** Results: wait through "Scoring"; if scoring failed, press "Score again"
 *  (the evaluating screen's retry); then check the v2 report's parts. */
async function results_(page, tag) {
  const scoring = page.getByText('Scoring', { exact: false }).first();
  if (await scoring.isVisible().catch(() => false)) await page.screenshot({ path: `${SHOTS}/interview-scoring-${tag}.png` });
  const again = page.getByRole('button', { name: 'Score again' });
  await Promise.race([page.locator('.iv-verdict').waitFor({ timeout: 300000 }), again.waitFor({ timeout: 300000 })]);
  if (await again.isVisible()) {
    await page.screenshot({ path: `${SHOTS}/interview-score-failed-${tag}.png` });
    await again.click();
    check(`${tag}: scoring had failed: "Score again" pressed`, true);
    await page.locator('.iv-verdict').waitFor({ timeout: 300000 });
  }
  const text = await page.locator('main').innerText();
  check(`${tag}: results: score, strong, weak, focus next, missing, wrong, cards`,
    /\d+(\.\d)?%|No score/.test(await page.locator('.iv-verdict').innerText())
    && ['Strong topics', 'Weak topics', 'Focus next', 'What was missing', 'What was wrong', 'Questions and answers']
      .every((h) => text.toUpperCase().includes(h.toUpperCase())));
  const sideways = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check(`${tag}: results fit the width (no sideways scroll)`, sideways <= 1, `${sideways}px`);
  const outline = page.locator('details.iv-outline').first();
  check(`${tag}: the answer outline starts collapsed`, !(await outline.evaluate((d) => d.open)));
  await outline.locator('summary').click();
  check(`${tag}: and opens`, await outline.evaluate((d) => d.open));
  await page.screenshot({ path: `${SHOTS}/interview-results-${tag}.png`, fullPage: tag.includes('desktop') });
}

async function typedInterview(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, colorScheme: 'light' });
  const page = await ctx.newPage();
  const errors = [];
  watch(page, errors);
  const tag = 'desktop-light';
  await page.goto(`${BASE}/interview`, { waitUntil: 'networkidle' });
  check('rail: the interview link is visible', await page.locator('.tk-rail a[href="/interview"]').isVisible());
  const total = await setUp(page, { input: 'Typing', tag });
  await page.screenshot({ path: `${SHOTS}/interview-session-${tag}.png` });
  for (let i = 0; i < total; i += 1) {
    await waitReady(page);
    if (i === 1) { await page.getByRole('button', { name: 'Hint' }).click(); await waitReady(page); }
    if (i === 2) { await page.getByRole('button', { name: 'Skip' }).click(); continue; }
    await typeGap(page);
    await page.locator('#iv-typed').fill(i === 3 ? 'a first try' : 'Inertia is why a body keeps moving; force equals mass times acceleration.');
    await page.getByRole('button', { name: 'Add to answer' }).click();
    const blocked = await nextButton(page).isDisabled();
    await waitReady(page);
    if (i === 0) check('typed: next is off while the piece is added', blocked);
    check(`typed Q${i + 1}: the piece shows in "your answer so far"`, (await soFar(page)).length > 0, await soFar(page));
    if (i === 3) {
      await page.getByRole('button', { name: 'Redo' }).click();
      await waitReady(page);
      check('typed: redo clears the answer so far', (await soFar(page)) === 'Nothing yet.');
      await typeGap(page);
      await page.locator('#iv-typed').fill('Mass measures inertia.');
      await page.getByRole('button', { name: 'Add to answer' }).click();
      await waitReady(page);
    }
    if (i === total - 1) check('typed: the last button reads "Finish"', (await nextButton(page).textContent()) === 'Finish');
    await nextButton(page).click();
  }
  await results_(page, tag);
  const id = new URL(page.url()).searchParams.get('id');
  const md = await page.request.get(`${BASE}/api/interviews/${id}/report.md`);
  const mdText = await md.text();
  check('markdown download: 200, attachment, the report', md.status() === 200
    && (md.headers()['content-disposition'] || '').includes('attachment') && mdText.length > 200, mdText.slice(0, 60));
  await pdfCheck(ctx, id);
  await page.goto(`${BASE}/history?tab=interviews`, { waitUntil: 'networkidle' });
  await page.locator('.hs-open').first().click();
  await page.locator('.iv-verdict').waitFor({ timeout: 30000 });
  check('history: the interviews tab opens the results', true);
  await page.screenshot({ path: `${SHOTS}/interview-history-${tag}.png` });
  await page.goto(`${BASE}/loopback`, { waitUntil: 'networkidle' });
  check('sidebar: the interview link is visible', await page.locator('.sidebar-nav a[href="/interview"]').isVisible());
  check(`${tag}: no console errors`, errors.length === 0, errors.slice(0, 2).join(' || '));
  await ctx.close();
}

async function pdfCheck(ctx, id) {
  const page = await ctx.newPage();
  await page.addInitScript(() => { window.print = () => {}; }); // page.pdf prints instead
  await page.goto(`${BASE}/interview?id=${id}&print=1`, { waitUntil: 'networkidle' });
  await page.locator('.lc-pr-head').waitFor({ timeout: 30000 });
  await page.emulateMedia({ media: 'print' });
  const dir = mkdtempSync(join(tmpdir(), 'vaani-iv-pdf-'));
  await page.pdf({ path: join(dir, 'report.pdf'), format: 'A4', printBackground: true });
  execFileSync(PDFTOTEXT, ['-enc', 'UTF-8', join(dir, 'report.pdf'), join(dir, 'report.txt')]);
  const text = readFileSync(join(dir, 'report.txt'), 'utf8').replace(/\s+/g, ' ').toUpperCase();
  const missing = ['MOCK INTERVIEW', 'FOCUS NEXT', 'QUESTIONS AND ANSWERS', 'ANSWER OUTLINE', '%'].filter((w) => !text.includes(w));
  const leaked = NEVER.filter((w) => text.includes(w));
  check('pdf: the report is in it (page.pdf + pdftotext)', missing.length === 0, missing.join(', '));
  check('pdf: no error text', leaked.length === 0, leaked.join(', '));
  results.push(`     pdf: ${(readFileSync(join(dir, 'report.txt'), 'utf8').match(/\f/g) || []).length} page(s), ${text.length} characters`);
  await page.close();
}

async function voiceInterview(browser) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: 'dark', permissions: ['microphone'] });
  const page = await ctx.newPage();
  const errors = [];
  watch(page, errors);
  const tag = 'phone-dark';
  await page.goto(`${BASE}/interview`, { waitUntil: 'networkidle' });
  check('phone bar: the interview link is visible', await page.locator('.tk-phonenav a[href="/interview"]').isVisible());
  const total = await setUp(page, { input: 'Voice (push to talk)', tag });
  const hold = page.locator('.iv-hold');
  for (let i = 0; i < total; i += 1) {
    await waitReady(page);
    const before = await soFar(page);
    if (i % 2 === 0) { // the mouse: press and hold the big button
      const box = await hold.boundingBox();
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
    } else { // the space bar, with focus on nothing in particular
      await page.evaluate(() => document.activeElement?.blur());
      await page.keyboard.down('Space');
    }
    await page.waitForTimeout(600);
    const recording = await hold.evaluate((b) => b.classList.contains('iv-hold-on'));
    const nextOff = await nextButton(page).isDisabled();
    if (i === 0) await page.screenshot({ path: `${SHOTS}/interview-recording-${tag}.png` });
    await page.waitForTimeout(4400);
    if (i % 2 === 0) await page.mouse.up(); else await page.keyboard.up('Space');
    const nextOffAfter = await nextButton(page).isDisabled();
    check(`voice Q${i + 1} (${i % 2 === 0 ? 'mouse' : 'space bar'}): recording state, next off while recording and transcribing`,
      recording && nextOff && nextOffAfter);
    await waitReady(page);
    const after = await soFar(page);
    check(`voice Q${i + 1}: the transcript is added to "your answer so far"`, after !== before && after !== 'Nothing yet.', after.slice(0, 50));
    await nextButton(page).click();
  }
  await results_(page, tag);
  check(`${tag}: no console errors`, errors.length === 0, errors.slice(0, 2).join(' || '));
  await ctx.close();
}

/** --resume: one interview's results at 390 px dark (see the top). */
async function resumeInterview(browser, id) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: 'dark' });
  const page = await ctx.newPage();
  const errors = [];
  watch(page, errors);
  const tag = 'phone-dark';
  await page.goto(`${BASE}/interview?id=${id}`, { waitUntil: 'networkidle' });
  check('phone bar: the interview link is visible', await page.locator('.tk-phonenav a[href="/interview"]').isVisible());
  await results_(page, tag);
  if (arg('--pdf')) await pdfCheck(ctx, arg('--pdf')); // another scored interview's PDF
  check(`${tag}: no console errors`, errors.length === 0, errors.slice(0, 2).join(' || '));
  await ctx.close();
}

mkdirSync(SHOTS, { recursive: true });
process.env.VAANI_PROXY_TARGET = 'http://127.0.0.1:8766';
const backend = startBackend();
await backend.ready;
const vite = await createServer({ root: ROOT, logLevel: 'silent', server: { port: 5174, strictPort: true, host: '127.0.0.1' } });
await vite.listen();
const browser = await chromium.launch({
  headless: true,
  args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
    `--use-file-for-fake-audio-capture=${WAV}`, '--autoplay-policy=no-user-gesture-required'],
});
try {
  if (arg('--resume')) await resumeInterview(browser, arg('--resume'));
  else {
    await typedInterview(browser);
    await voiceInterview(browser);
  }
} catch (err) {
  check('the run finished', false, err.stack || String(err));
} finally {
  await browser.close();
  await vite.close();
  results.push(`     backend: ${await backend.stop()}`);
}
for (const r of results) console.log(ascii(r));
console.log(`\n${results.filter((r) => r.startsWith('ok')).length} ok, ${failures} failed`);
process.exit(failures ? 1 : 0);
