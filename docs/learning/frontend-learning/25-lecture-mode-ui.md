# 25. Lecture mode in the browser

Branch: `feat/lecture-mode-ui`

## 1. What

This PR adds the browser side of lecture mode: a page at `/lecture` (a "Lecture" entry in the
sidebar). On it a teacher lists their lectures, writes a plan for a new one, gives it audio (by
uploading a file or by recording in the browser), waits while the server works, and then reads
a report that compares what happened with the plan. It talks to the backend routes in
`docs/contracts.md` section 5. It adds no npm package and changes no backend behaviour. Two
small wiring fixes came with it: Vite now forwards `/api` to the backend, and a test proves the
backend's catch-all page never answers an `/api` path.

## 2. Why

The backend (learning doc backend-learning/27) can already turn a recording into a report, but
only through raw HTTP calls. Without a page, no teacher can use it. Nothing here is on the live
voice path, so no latency number applies and none was measured. The recording and the retry
queue were exercised in a real Chromium with a fake microphone (see Known issues for what was
and was not real).

## 3. How

Two ideas first.

*A proxy.* The page is served by Vite on one address and the API runs on another. If the
browser called the API directly, it would be a different "origin" (address) and the sign-in
cookie would not follow. So Vite's dev server forwards every `/api` call to the backend. To the
browser, everything is one origin. `vite.config.js` holds the rule, next to `/auth` and `/ws`.

*A retry queue.* Sending a file can fail for a second (Wi-Fi). A queue is a list that keeps the
item until it has really been delivered, then removes it. The server ignores a chunk number it
already has, so sending the same chunk twice does no harm.

The flow, by file (all in `frontend/src/lecture/` unless named):

1. `router.jsx` adds the `/lecture` route inside the sidebar layout; it is behind the same
   sign-in check as `/talk`. `Sidebar.jsx` adds the entry. `LecturePage.jsx` is the only
   route; the address's query part chooses the screen (`?new=1` form, `?id=` one lecture, nothing
   for the list), so a reload keeps you where you were.
2. `LectureList.jsx` shows title, date and a status chip, opens a lecture, and deletes after a
   confirm box. `LectureForm.jsx` collects the plan; `lectureForm.js` checks it first and each
   problem appears beside its field, including the required "the class has been told" box.
3. `LectureDetail.jsx` looks at the lecture's status. "Recording" means "created, no audio yet":
   it shows `UploadPanel.jsx` and `RecorderPanel.jsx`.
4. Upload: one request with the whole file and a progress bar. Browsers cannot report upload
   progress through `fetch`, so `lectureApi.js` uses the older `XMLHttpRequest` for this one call.
5. Recording: `useLectureRecorder.js`. The server decodes each chunk alone, so each must be a
   complete audio file, but the browser's recorder only writes a file header at the very start.
   So every 30 seconds a new recorder starts on the same microphone and then the old one is
   stopped; the overlap is a few milliseconds, so no speech is lost. Each finished file goes
   into `chunkQueue.js`, which posts it with its number and its start time. "End lecture" stops
   the last recorder, waits until the queue is empty, then calls finish.
6. Processing: `LectureDetail.jsx` asks the server every 3 seconds. On "failed" it shows the
   server's error text.
7. Ready: `reportView.js` turns the report JSON and the transcript into plain data (headline,
   bar widths, labels, notes); `ReportView.jsx` only draws it. `TranscriptView.jsx` lists the
   segments. Clicking any report item scrolls the transcript to that segment and marks it.
   The labels use LECTURE API v0.2's words (`found`, `partly_found`, `not_found_in_recording`;
   `answer_found`, `no_answer_found`). They describe what the recording shows, never a verdict on
   the teacher, and the report's `note` is shown with every report.

## 4. When

The list loads when the page opens. The queue sends a chunk the moment its recorder stops, and
tries again every 5 seconds; "End lecture" tries up to 6 rounds, 2 seconds apart, before it
says how many chunks could not be sent. Polling runs only while the status is "processing".
While recording, closing the tab shows the browser's own "leave site?" box. The timings are
constants in `src/config.js`.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| One route, screen chosen by the query string | A route per screen (`/lecture/new`, `/lecture/:id`) | More routes to guard and test, for three small screens; the query string already survives a reload. We lose clean URLs |
| Restart MediaRecorder every 30 s | MediaRecorder's timeslice option | Its later blobs have no header, so the server cannot decode them alone; we would have to join them in the browser or change the backend |
| In-memory retry queue | Keeping chunks in IndexedDB (the browser's database) | Survives a closed tab, but needs more code and a cleanup story; we accept losing the waiting chunks and warn before closing |
| `XMLHttpRequest` for the upload only | `fetch` with a progress estimate | `fetch` cannot say how much of the body was sent, so the bar would be a guess |
| Poll every 3 seconds | A WebSocket or server-sent events for status | The server has no such route (lecture mode is HTTP only, on purpose); a new channel for a job that lasts minutes buys nothing |
| Plain node test scripts for the logic | Adding a test framework such as Vitest | The project's tests are plain scripts and a new dependency needed approval; we lose a browser-like test environment |

## 6. Known issues

- The end-to-end run used the backend's test stand-ins for transcription and for the analysis
  model, because Groq, Gemini and the model downloads are unreachable from where this was built.
  The page, the proxy, upload, polling, report and delete ran for real; the transcript text and
  report contents came from the stand-ins ("call 1 part one"), not from speech.
- `backend/scripts/make_lecture_audio.py` needs Windows speech synthesis, so the test audio was a
  generated 65-second tone instead. A run with that script and a real key is still to do.
- `pytest` here: 492 passed, 10 failed. All 10 are in `tests/test_tts_piper.py` because the
  Piper voice files are not downloaded in this build environment; they are not lecture tests.
- Recording was tried only in Chromium with a fake microphone, and one chunk post was made to
  fail on purpose (it was retried and accepted). Safari and Firefox were not tried.
- Layout was checked at a desktop width, in light and dark. A phone width was not checked.
