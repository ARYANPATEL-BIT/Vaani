# 42 — Plain error messages instead of raw provider errors

Branch: `feat/landing-refresh` (the same working tree as document 41; commit separately)

## 1. What

When something fails, the app now shows a plain sentence that says what did not work
and what the user can do. It never shows the raw error. Examples of raw errors are
"language model request failed: gemini: stream error 503" and "LLM_FAILED: the model
provider failed". The Observe report lost its "Details" toggle. Each failed part now
reads, for example, 'Study notes for "Friction" couldn't be made right now. This is
usually temporary.' The two PDFs leave a failed part out, with no message. The raw
text still exists for a developer: it goes to `console.debug`. Frontend only.

## 2. Why

Raw errors leak vendor names, status codes and internal routes ("retry with POST
.../score") to students and teachers. They cannot act on any of it, and it looks
broken. Nothing was measured: this changes words, not the conversation path.

## 3. How

- **`frontend/src/api/plainError.js`** is the one rule. `looksTechnical` spots raw
  text: a provider's name, an exception or stack word, a 4xx or 5xx code, a route.
  `logRaw` writes the raw text to `console.debug`. `console.debug` is the browser's
  quietest log level: devtools shows it only with "Verbose" ticked, and the page
  never does. `plainOr(text, fallback)` keeps a plain sentence and swaps a raw one
  for the fallback.
- **`lecture/lectureApi.js` `describe()`** turns every failed request into the
  user's sentence. Lecture, history and interview calls all share it. No answer
  gives `OFFLINE`. A 5xx gives `TEMPORARY`. A refusal (4xx) shows the backend's own
  `message`, which is written for users ("No audio yet: record or upload first."),
  unless it looks technical. Two codes whose text embeds an exception or a route
  (`LECTURE_BAD_AUDIO`, `INTERVIEW_SCORE_FAILED`) always get a fixed sentence.
  **`api/studioApi.js`** does the same for the voice studio.
- **The report.** `lecture/reportErrors.js` names each failed part (`partName`) and
  builds the sentence (`partFailed`). `SectionErrors.jsx` draws the sentences and
  logs each raw `detail` once, in an effect. `ReportNotes`, `ReportSummary` and
  `ReportFeedback` no longer print "(the model request failed)" lines. A failed
  part is simply absent there, because the panel already names it.
- **The PDFs.** `PrintReport.jsx` draws only the sections `printView.js` marks
  available. The "Not available for this lecture." placeholder is gone.
- **Stored failures.** A failed lecture (`FailedScreen.jsx`) and a failed interview
  plan or scoring (`interview/StatusScreen.jsx`) show a fixed sentence from
  `lectureContent.js` or `interviewContent.js`. They pass the server's `error` to
  `logRaw`.
- **Live sockets.** On Talk, `turnState/turnContracts.js` maps each error code to a
  plain sentence, and `useAudioCapture.js` no longer puts the code in front of it.
  In the interview, `sessionState.js` picks a note from `SESSION_NOTES` by code. The
  Write-in box (`useWriteIn.js`) and the microphone and loopback messages follow
  the same rule.
- **Sign-in.** The alert tags in `login/loginContent.js` lost their status codes
  ("403 · not on the list" became "Not on the list").

No "Try again" button was added to the report. The backend has no route that re-runs
a ready lecture's analysis or one part of it. `/finish` and `/completion` only work
while a lecture is still recording or waiting.

## 4. When

Whenever a request fails, a socket sends an `error` message, or a page shows a
stored failure (a failed lecture or interview, or a report with `errors`). Each
raw text is logged when it arrives, or when its screen first draws it.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Show the backend's 4xx message unless it looks technical | Replace every server message with a fixed sentence | Refusals such as "Too noisy: move to a quiet room" tell the user exactly what to fix. A fixed sentence would lose that. |
| A fixed sentence for stored job failures (lecture, interview) | Filter them with `looksTechnical` like refusals | Stored failures are exception text by design ("planning failed: ..."). Even a harmless-looking one ("timed out") is not written for users. |
| `console.debug` for the raw text | `console.error` | `console.error` is red in devtools and many tools report it as a page fault. These are expected, handled failures. |
| One rule in `plainError.js`, used by every area | A message map per page | The pages would drift apart, and a new page would forget the rule. |

## 6. Known issues

- `looksTechnical` is a word list. A raw error that names no provider, code,
  exception or route ("timed out") passes as plain on the paths that filter
  (refusals, Write-in, unknown socket codes). Stored failures are never filtered.
- A refusal with a 4xx or 5xx-looking number in it ("at most 500 characters") gets
  the general sentence and loses its limit.
- "Only N questions could be grounded" (the interview's plan notice) is still shown
  as the server writes it. It is a status note, not an error.
- Checked in headless Chrome with a fake failed report
  (`docs/findings/plain-errors/`), and by `src/api/plainError.test.js`. Not checked
  against a live backend failure.
