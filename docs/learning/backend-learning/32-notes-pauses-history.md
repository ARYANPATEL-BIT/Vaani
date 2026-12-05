# 32 - Study notes, one pause rule, and a history per user

Branch `feat/notes-history` (uncommitted). LECTURE API v0.4 -> v0.5, new HISTORY API v0.1,
schema v5 -> v6 (`docs/contracts.md` sections 5 and 6). Builds on doc 31.

## 1. What

Three features. **Study notes**: after stage 2, one model request per topic writes notes of
that topic as it was taught, from that topic's transcript lines only, plus a "Not taught in this
lecture" list built in code. They replace stage 3's key points. **Pauses**: every silence of 20 s
or more is listed with its start, end and length; the second, 60 s "dead time" rule is gone.
**History**: each voice session now records its signed-in owner, and a new `/api/history` lists
my conversations and lectures, shows one conversation's turns, and deletes one.

## 2. Why

The report said what was covered, but a student could not study from it. The two silence rules
(20 s on the timeline, 60 s as "dead time") described the same thing twice with different
answers. And a user had no way to read a past conversation. On the synthetic lecture the eval
passed 20 of 20 checks with 8 model requests (budget 9) and 57.0 s from upload to report; every
notes section cited only its own topic's lines (`docs/findings/lecture-mode/eval_synthetic_20261206.txt`,
report and Markdown `report_v3_notes_20261206.json` and `.md`). That lecture has no 20 s silence,
so the pause list was empty there; the threshold is checked by unit tests only. Not measured on a
real classroom or in Hindi.

## 3. How

Two ideas first. **Grounding** means a model may only use the text it is given; here each request
gets one topic's lines, and code checks that every section points at those lines (a check we can
run) besides the prompt's rule (one we cannot fully check). A **foreign key** is a column that must
name a row of another table (`turns.session_id` names a session), so the turns of a session have
to be deleted before the session itself.

1. **Study notes** (`lectures/study_notes.py`, called from `analyze.py` after stage 2). For each
   topic with labelled segments: one request with the topic's name, scope note, the audience and
   ONLY those lines. The prompt's hard rule: only what the teacher said, in the teacher's order, no
   extra facts, no corrections, "[unclear in recording]" where unclear. The reply is sections, each
   a heading, points and segment ids. A section citing no segment, or one outside its topic, is
   dropped and counted. A topic whose request fails twice loses only its notes.
2. **Not taught** (code, same file). From stage 2's checked concepts: the not-covered ones, each
   with one line on what it is, and, separately, the ones planned for a later class. Stage 2 now
   writes that `what_it_is` line for every concept (`judge.py`); the study notes never add facts,
   so the "what to study" line has to come from the judge.
3. **Stage 3** (`notes.py`) now returns only strengths and top improvements.
4. **Pauses** (`metrics.py`). `pauses()` lists every timeline pause (a gap of at least `pause_s`,
   20 s, so 19 s is not one and 20 s is) with whole seconds, plus the count and total. `dead_time`
   and `[lecture].dead_time_s` are deleted. `summary.py` writes "12:40 to 13:05 (25 s)".
5. **Owner** (`schema_v6.sql`, `auth.py`, `gateway.py`, `session.py`, `turn_log.py`). v6 adds
   `sessions.owner_email`. At connect time the gateway reads the email from the cookie the handshake
   just accepted (`auth.owner_of`), and the turn log writes it on the session row. Turns already kept
   the user's words and the model's whole reply, so no turn column was added.
6. **History API** (`vaani/history.py`). Owner-only through the lecture routes' dependency
   (`lectures/api.py` `signed_in`). It reads on a read-only connection and deletes the turns, then
   the session, in one transaction on the writer thread. Someone else's id, or a pre-v6 session,
   gets 404 `HISTORY_NOT_FOUND`.

## 4. When

Study notes and pauses: once per lecture, after `finish`. The budget is now 3 + 2 x (topics with
segments) requests: stage 1, the expectations inference when needed, stage 3, and per topic the
judge and the notes. It is logged at the end of each analysis. Owner: once per WebSocket
connection, before `accept`; nothing changes per turn. History: on each page load or delete.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| One notes request per topic, only its lines | One request writing notes for the whole lecture | Each topic's notes could borrow from another's lines, and one bad reply would lose every topic's notes |
| "What it is" from stage 2 | Let the notes request explain the missing concepts | The notes' rule is "only what the teacher said"; mixing outside facts into them would break it |
| One pause rule at 20 s | Keep 20 s for the timeline and 60 s for dead time | Two numbers for one idea gave two different counts of "silence" in one report |
| Owner read from the cookie at connect time | Send the email in `session.start` | A client could claim any email; the cookie is signed by the server |
| A NULL owner for older sessions, never listed | Give them to the current user at migration | Nobody knows whose they were; showing them to the wrong person would leak a conversation |
| Reuse `reply_generated` as the reply | Add a `reply_full` column | It already holds every delta up to a cut; a second copy could drift |

## 6. Known issues

- One lecture only, English, 2.8 min, no long pause (`eval_synthetic_20261206.txt`). Whether the notes
  ever add a fact the teacher did not say is checked by eye only, not by code.
- Study notes add up to one request per topic: a 12-topic lecture now needs up to 27 requests, at
  least 162 s at the 6 s pacing (arithmetic, not measured).
- The gateway change adds one cookie read per connection; not measured, the turn path is unchanged.
- Report v3 reports written before v0.5 have no notes and no pause list; they are shown without them.
- `lectures/api.py` is still over 300 lines (about 360).
