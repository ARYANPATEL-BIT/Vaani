# 34. Observe report: interview questions with a self-test toggle

Branch: `feat/interview-questions` (uncommitted). Reads LECTURE API v0.8's optional
`notes.detailed[*].questions` (`docs/contracts.md` section 5). No new npm package. The
backend half is `backend-learning/38-interview-questions.md`.

## 1. What

Under each topic's study notes, the report page now shows that topic's **interview
questions**. They come in two lists that are never mixed: "Taught in class" and "Beyond this
class: general knowledge, not from the lecture". Each list is grouped by concept. Each
question carries a level tag (Basic, Intermediate, Advanced, Scenario) and a Taught or
Beyond badge (the Beyond badge has a dashed border). The answer outline (the key points)
stays hidden until the student presses "Show answer outline", so they can answer in their
head first. The print view (Download PDF) shows every outline, with no button.

## 2. Why

A student revising from the notes needs to test themselves, not only re-read. Hiding the
answer until asked is the simplest form of self-testing. Printing the outlines keeps the PDF
complete on paper, where nothing can be pressed. Not on the conversation path: no latency
number. Checked: lint, the build and `npm test` (all suites pass). The page was not opened
in a browser for this change (see Known issues).

## 3. How

Some terms first. A **pure function** takes values in and returns a value and changes
nothing else, so plain `node` can test it without a browser. **React state** (`useState`) is
a value a component remembers between draws; React draws the component again only when
the state is replaced by a **new** object, never when the old one is changed in place.
`aria-expanded` tells a screen reader whether the button's content is open. `aria-controls`
names the element it opens.

1. `src/lecture/questionView.js` (pure). `questionsOf(topicIdx, questions)` splits the
   report's list into `taught` and `beyond`. It groups each by concept in the order concepts
   first appear (a `Map` keeps insertion order). It keeps the server's order inside a
   concept (basic to scenario). Each question gets a `key` such as `"2-0"` (topic 2, first
   question), which React needs to tell list items apart. A report from before v0.8 has no
   `questions`, so the default `[]` gives two empty lists.
2. The toggle is a **Set** of open keys (a Set holds each value once). `toggleOutline(open,
   key)` returns a new Set with that key added or removed, never the old one changed.
   `outlineShown(open, key, print)` is true on paper, or once the key is in the Set.
3. `src/lecture/reportView.js`, `studyOf`: each topic gains `questions:
   questionsOf(...)`.
4. `src/lecture/ReportQuestions.jsx` draws one topic's two lists. It holds the Set in
   `useState`, and its button calls `setOpen(now => toggleOutline(now, key))`. That form
   reads the latest state even if two presses come quickly. With both lists empty it draws
   nothing. The hook still runs first: React matches hooks by their order, so a hook
   cannot sit after an early `return`.
5. `src/lecture/ReportNotes.jsx` puts `ReportQuestions` under each topic's sections and
   passes `print` through. `src/lecture/PrintReport.jsx` renders `<ReportNotes print />`.
6. Styles: `src/lecture/lectureReport.css` (`.lc-questions`, `.lc-q-*`), reusing the
   existing chip style for the tags.

**Where to look if it fails.** No questions on a topic that has notes: check the report JSON
for `questions` (the backend may have dropped them all, or stage 2 failed for the topic). A
crash on an old report would point at `questionsOf`; its default handles the missing field
(tested).

## 4. When

When the report page or the print view draws a ready report. Pressing "Show answer outline"
changes only that question's state; nothing is sent to the server.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| A button with `useState` and pure helpers | The HTML `<details>` element, which opens and closes by itself | `<details>` stays closed when printed, so the PDF would lose the outlines without extra print code; its state cannot be tested in `node` either |
| Tests on pure helpers in plain `node` | jsdom and Testing Library to render the component | Two new dev dependencies for one button; the project's tests run without a DOM, and you asked for none |
| One Set of open keys for the topic | One `useState` per question | The same result, but the toggle rule could not live in a pure function and be tested |
| Taught and beyond as two lists | One list with a badge on each | The spec says never mixed; a reader must see at a glance which answers came from the class |

## 6. Known issues

- Not opened in a browser for this change. Layout at 390 px and in ink mode was not
  checked. The print view was not printed to PDF.
- No link from a taught question to its transcript lines yet. The `segment_ids` are in
  the report, but a button inside a button-like row would nest controls.
- The open outlines reset when the page reloads (state only, not stored).
- The level and scope words are English even in a Hindi report: they are fixed labels,
  like the concept chips.
