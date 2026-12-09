# 43. Pre-demo fixes: the database writer, Gemini's errors and JSON, two PDFs

Branch: `fix/pre-demo`. Frontend parts: `frontend/src/lecture/` (no separate frontend document).

## 1. What

Eight fixes before the demo. (1) The database writer thread no longer dies when a task waiting
for its write is cancelled. (2) Gemini's error event in the middle of a reply now raises an
error instead of being ignored. (3) Stage 2 checks each improvement tip on its own. (4) Observe's
analysis asks Gemini for JSON mode, logs why each call stopped, and reads only the first JSON
value of a reply. (5) A failed part of a report is named in plain words, the technical text
behind "Details". (6) The one PDF is now two: study notes and an educator review. (7) The
interview page is hidden on dev. (8) Deploy checks and a rollback runbook
(`docs/deploy/smoke-and-rollback.md`).

## 2. Why

**Why a language model writes broken JSON.** A model writes its reply one token (a word piece)
at a time, each one picked because it is likely to come next. Nothing checks the text against
JSON's grammar while it is written, so a long reply can miss a comma, add a sentence around the
object, or write the object twice. And the text reaches us as a stream that can stop half way:
if the server fails after it has started answering, what we hold is the first part of a JSON
object. Both happened. The lecture "Data Intensive Application" lost two parts: one reply was
"trailing characters at line 2 column 1" (a second value after the first; our old parser took
the text from the first `{` to the last `}`, so it swallowed both), the other "expected `,` or
`]` at line 1 column 2693", a reply cut off. Re-running it showed one way a reply gets cut: Gemini
sent "503 high demand" as an event in the middle of two replies (2 of 13 calls,
`docs/findings/observe-json/reanalyse_4d6e0a89_20261209.txt`), and the old provider ignored such
an event, so a cut reply looked complete.

**The other bugs.** A cancelled waiter made the writer thread raise and stop, and every later
write was lost silently. One tip written as an object instead of text made stage 2's whole reply
invalid, and the topic lost its concept list. The report printed raw errors to teachers, and
one PDF mixed what students need with what the teacher needs.

## 3. How

**(1) `backend/vaani/db.py`.** A `Future` is a box that will later hold a result; one thread
fills it, another waits on it. The writer thread fills it; the asyncio task waits on it through
`asyncio.wrap_future`, which also cancels the box if the task is cancelled. Filling a cancelled
box raises. Now, before each write, the thread calls `set_running_or_notify_cancel()`: it says
False for a box already cancelled (so no answer is given), and once it says True the box can no
longer be cancelled, so the answer always fits. The write itself still runs.

**(2) `providers/gemini.py`.** Gemini streams with Server-Sent Events: lines `data: {json}`.
Once the HTTP status 200 is sent, a later failure can only come as one more event,
`{"error": {"code": 503}}`. That event now raises the same typed error an HTTP 503 does (one
helper, `_typed`, maps both). What happens next is the callers' existing logic, unchanged:
`providers/chain.py` fails over to another provider only before the first word, so in talk a
late 503 after some words gives `LLM_FAILED` and never a second, repeated answer; in Observe,
`lectures/model.py` sends the request again once.

**(4) JSON mode.** `LLMProvider.stream` takes an optional `json_schema` (a JSON Schema: a
standard way to write "an object with these fields of these types"), passed through the chain
and `ModelCaller.ask`. Gemini then gets `responseMimeType: application/json` and the schema as
`responseJsonSchema`, and does constrained decoding: at each step it only allows tokens that keep
the text valid JSON of that shape. Groq accepts the argument and ignores it; talk never passes
one. The schemas for stage 2, the study notes and stage 3 are written by hand, without `$ref`
links, in `lectures/json_schemas.py`; `tests/test_analysis_json.py` checks each one has the same
fields, types and limits as its pydantic shape, so they cannot drift apart. JSON mode does not
make a reply complete (a stream can still stop), so `model._parse` still reads it: from the
first `{` it reads exactly ONE JSON value (`json.JSONDecoder.raw_decode`), ignores and counts
what follows, then validates the value in full. Gemini also logs one line per call: why it
stopped (`finishReason`: STOP, MAX_TOKENS...; "none" when the stream just ended) and the token
counts, never the text.

**Waiting out a busy provider.** A 503 "high demand" or a 429 means "try later", so
`ModelCaller._complete` (analysis only: Observe's stages, interview planning and scoring; talk
never uses it) sends the request again after 10 s, then 30 s (`[lecture]
analysis_overload_waits_s`), logging each wait. Any other error does not wait. A busy answer
before any text arrives from the one-provider chain as `ProvidersExhaustedError`; `overloaded`
looks inside it. Worst case per step: each of its up to 3 tries (first, resend, invalid-JSON
retry) can take 3 requests, so 9 requests (3 before) and 120 s of waiting.

**(3) `lectures/judge.py`.** `improvement_tips` is untyped in the shape, and `_tips` keeps
non-empty strings, at most 3; every other item is dropped and added to `dropped_findings`.

**(5, 6) The page.** `reportErrors.js` names each `report.errors` key ("Assessment of
"DNS""), and `SectionErrors.jsx` shows it with a `<details>` toggle, the browser's own
open/close box. `printView.js` lists each PDF's sections; `PrintReport.jsx` draws them for
`?print=notes` or `?print=review` (the old `?print=1` gives the review). A section the lecture
does not have prints "Not available for this lecture."; error text is never drawn on paper.

**(7, 8)** The interview's nav links, route and history tab are hidden on dev (its backend
merged, its page not yet reworked). Schema v10 is one-way: older code refuses a v10 file, so a
rollback restores the database backup with the old commit.

## 4. When

(1) Every queued write. (2) Every Gemini event, in talk (failover only) and in analysis. (3, 4)
During a lecture's analysis, per topic for stages 2 and the study notes, once for stage 3.
(5, 6) When a report is opened or a PDF button is pressed. (8) Once per deploy.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| `set_running_or_notify_cancel()` before the write | Check `done()` just before setting the result | A cancel landing between the check and the set still raises; the chosen call closes that gap |
| Raise the typed error on a mid-stream error event | Keep the partial text and let JSON validation reject it | Talk would still treat a cut reply as complete and save it in history; Observe would retry with a misleading "invalid JSON" note |
| Gemini JSON mode plus our own parse and validation | Validation and retry alone, as before | Two real parts were lost to broken JSON; each retry costs a paid request and can fail the same way |
| Hand-written schemas, no `$ref` | Send pydantic's `model_json_schema()` | It nests shapes behind `$ref` links, and Gemini supports only part of JSON Schema; a flat schema is the safe form |
| Read the first JSON value (`raw_decode`) | First `{` to last `}` | It swallows a second object or a stray `}` in trailing text; that is the "trailing characters" error |
| Wait 10 s, then 30 s, on 503 or 429 only | Retry at once, or on every error | A busy provider is still busy a moment later; a timeout or bad request is not fixed by waiting, and each try is a paid request |
| Two print views of one report | One PDF with a section picker | Teachers and students would each have to pick; two fixed buttons say what each file is |

## 6. Known issues

- The real re-analysis (13 Gemini requests) passed both old failures with no invalid JSON in 10
  JSON-mode replies, but lost the third topic's assessment (`assessment.2`) to two 503s in a
  row; JSON mode is tried on
  this one lecture only (`docs/findings/observe-json/reanalyse_4d6e0a89_20261209.txt`).
- No call ended with MAX_TOKENS and no thinking tokens were reported, so no output limit was
  set; a longer lecture may need one (same file).
- The page tells the teacher a part failed, but there is no re-run button: only
  `scripts/lecture_reanalyse.py` redoes it.
- The Gemini change was timed offline only: about 2 us per event, within noise
  (`docs/findings/observe-json/gemini_parse_bench_20261209.txt`); no live talk turn was timed.
- Both PDFs were checked on 3 stored lectures (`docs/findings/observe-pdf/browser_check_20261209.txt`),
  not on a Hindi report.
