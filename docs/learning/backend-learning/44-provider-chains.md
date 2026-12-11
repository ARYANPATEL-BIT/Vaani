# 44. Provider chains per job, failover before the first token, daily budgets

Branch: `feat/provider-chain`. Backend only.

## 1. What

Every job that calls a language model (talk, the interview judge, the interview planner and
scoring, Observe's analysis) now has its own **chain**: an ordered list of "provider:model"
entries, tried left to right, set in `[chains]` in `backend/config.toml` and overridable with
`VAANI_CHAINS__<JOB>`. Two new vendors, Cerebras and OpenRouter, come in through one
OpenAI-compatible provider. Every request is counted per provider and model, per day, in the
database (schema v11), and an entry near its free-tier daily cap is skipped before anything is
sent. Observe's speech-to-text gets a chain too (Groq, then local faster-whisper, with a
`transcribed_locally` flag). `python -m vaani.usage` prints today's counts.

## 2. Why

Free tiers limit requests per day. Groq allows 1000 a day for `gpt-oss-20b` and 2000 for Whisper,
OpenRouter 50 (the task brief), Gemini 500 (https://aistudio.google.com/rate-limit, our account);
all are in `[budget.caps]`. Before this branch the whole server shared one fixed list, Groq then
Gemini. Once Groq's day was used up, every request still went to Groq first, waited for its
refusal (HTTP 429, "too many requests"), and only then tried Gemini. That is a wasted round trip on every turn, and once both were used up, talk had no
third option. The judge's first model, `llama-3.1-8b-instant`, no longer exists on Groq
(`docs/findings/provider-chain/groq_models_20261210.txt`), so it is not in any chain.

## 3. How

**A token stream, and why "before the first token" is the rule for talk.** A model writes its
answer a few characters at a time (tokens). The provider sends each piece as it is made, over one
open HTTP response; that is "streaming". Talk speaks the first sentence while the model is still
writing the rest, so once a piece reaches the browser the user may be hearing it; restarting on
another provider would say the opening twice. So for talk: **switch providers only before the
first token; after it, a failure ends the reply** (`LLM_FAILED`). The other jobs show nothing
while they stream, so their chains **hold the reply until it is complete**: a mid-stream failure
drops the partial text and is handled like one before the first token (waits, next entry).

**The chain** (`providers/chain.py`, `ProviderChain`). It is itself a provider: callers ask it for
a stream and cannot tell it is several. It walks its entries. For each one:
1. **Skip check** (`providers/budget.py`, `Budget.skip_reason`): is today's count at 90% of the
   entry's cap, or is the entry inside a "Retry-After" wait? (A 429 may carry a `Retry-After`
   header: "ask again in N seconds".) If so, nothing is sent; the chain records "Skipped" and
   moves on at once. The 10% margin covers requests we did not count (a script on a laptop).
2. **Count** the request (`Budget.count`): +1 in memory, and one upsert queued on the database
   writer. An upsert is "insert this row, or if it exists add 1 to it", in one SQL statement.
   The write is **fire-and-forget**: put on the writer thread's queue (`db.py`), never awaited,
   so the talk path never waits for the disk.
3. **Stream** from the provider. If it fails before its first chunk (any time, in a holding chain)
   with a "their side" error (429, 413, a timeout, a 5xx), the next entry is tried. A 429 with
   Retry-After also records the wait. Our-side errors (bad key, bad request, unknown model, the
   per-process spend cap) are raised at once: another vendor would only hide them.
4. In the three analysis jobs only, a busy Gemini (503 or 429) is retried in place after 10 s,
   then 30 s, before moving on (`[chains] overload_wait_providers`). These waits used to live in
   `lectures/model.py`'s `ModelCaller`; they moved into the chain so they belong to one entry.
If every entry was skipped or failed, the chain raises `ProvidersExhaustedError`, carrying the
seconds until the next budget reset.

**What each job does then.** Talk (`reply.py`): says the busy line from `[reply_language.busy]` as a
normal reply, not kept in the conversation's memory. Judge (`interviews/follow_up.py`): no
follow-up, like its 4 s timeout, which covers the whole chain. Planner (`interviews/jobs.py`):
`plan_failed`, "Vaani is busy right now. Please try again later." Scoring and Observe analysis
(`jobs.py`, `lectures/analyze.py`): `ModelCaller` turns it into `Exhausted`, never a second pass
(the chain already failed over); the job keeps its state (`scoring`, `processing`) and runs again
later (`ExhaustedRetry` in `model.py`). If every entry was skipped for its budget, only midnight can
help, so it waits for the next reset. If any entry failed (a 5xx, a timeout, a Retry-After), the
outage may clear in minutes: it retries every 10 minutes, at most 6 times, then waits for the reset.

**Building the chains** (`providers/chains.py`), once at startup. First a guard (`refuse_keys`):
a model value or chain entry that starts like an API key (`gsk_`, `sk-`, `AIza`...) stops the
server, naming the variable, never the value: a model ID is logged, stored and sent, and a key
pasted into `VAANI_OPENROUTER__MODEL` once leaked that way in a smoke run. Then each string is
split on commas, each entry on its first colon (OpenRouter names contain colons). A provider
without its key is dropped with a log line, an unknown or malformed entry with a warning; an
empty chain stops the server. All chains share one `Budget`, one spend cap, one client a vendor.

**The OpenAI-compatible provider** (`providers/openai_compat.py`). Cerebras and OpenRouter copy
OpenAI's request and stream format, so one class serves both. OpenRouter can take a list of
models: the first goes as `model`, the whole list as `models`, tried in order inside one
request, still one chain entry to us; we log which model answered.

**Day boundaries** (`budget.py`). "Today" is the date in the provider's own reset zone: Gemini
resets at midnight Pacific (https://aistudio.google.com/docs/rate-limits), the rest at midnight
UTC. Each count row in `provider_usage` is keyed by that day, so a reset needs no job: a new day
is simply a new row. At startup today's rows are read back, so a restart remembers the count.

**One Whisper budget.** Live talk's Groq Whisper (`asr/groq.py`) counts every request (two with
the language pick) but never skips: only Observe stops at 90%, so talk keeps the last 10%.

**Observe speech-to-text** (`asr/fallback.py`, `SttChain`). Groq first (budget checked and
counted), then `local`: on a laptop the live faster-whisper model, on the Groq-only server a
`small` CPU int8 model loaded on first use, on a worker thread. Local segments set
`lectures.transcribed_locally`, returned by `GET /api/lectures/{id}` (LECTURE API v0.10).

## 4. When

At startup: chains built, disabled providers logged, today's counts loaded. On every model
request: one skip check and one count per entry tried; on every Observe chunk, the speech-to-text
chain. By hand: `python -m vaani.usage` (read-only; `docs/deploy/smoke-and-rollback.md` section 5).

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Count our own requests and skip at 90% | Rely on the vendor's 429 alone | Past the cap every call pays a failed round trip before the failover, on the talk path |
| Talk fails over only before the first token; other jobs hold the reply and fail over mid-stream | Hold talk's reply too | Talk would wait for the whole reply before speaking, and lose its fast first sentence |
| One chain per job, in `[chains]` | One shared list for every job | Talk needs the fastest first token; analysis needs large token limits; one order cannot serve both |
| Caps and chain strings in `config.toml` | A dict of defaults in code | Free-tier numbers change (Groq may cut limits on 14 Dec); a code change to edit a number breaks "config over constants" |
| One OpenAI-compatible class for Cerebras and OpenRouter | One file per vendor | Two copies of the same request and stream code, to fix twice |
| Keep `groq.py` as it is | Rebuild Groq on the new class | Bigger change; Groq's reasoning fields and its retired-model hint would move for no new behaviour |
| Fire-and-forget count writes | Await each write | The turn would wait on the disk; the count in memory is what the check reads |
| Retry in 10 min after a failure, at the reset after a budget skip | Always wait for the reset | A five-minute outage would hold a lecture's report until midnight UTC |

## 6. Known issues

- Only daily caps are counted; per-minute limits rely on the vendor's 429. Chain overhead with
  a budget: 10 to 16 us a call (`chain_overhead_20261210.txt`).
- Live, one call each (`docs/findings/provider-chain/smoke_20261210.txt`): Groq talk first
  token 837 ms (850 ms cold before); OpenRouter's free model 8200 ms, not streamed, so it is
  out of the talk chain (analysis chains only); its JSON mode was valid.
- On the CPU server the first `local` fallback downloads Whisper `small` into the `vaani-models`
  volume; its RAM use there is not measured (check `free -h`).
