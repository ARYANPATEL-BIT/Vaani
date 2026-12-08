/**
 * ReportQuestions -- one topic's interview questions, under its study notes.
 *
 * Two lists, never mixed: "Taught in class" (backed by this topic's own
 * transcript lines) and "Beyond this class" (general knowledge, deeper than
 * the class or about a concept it did not teach). Each list is grouped by
 * concept; each question shows its level and a Taught / Beyond badge.
 *
 * Self-test: the key points (the answer outline) stay hidden until the
 * student presses "Show answer outline" for that question. Which outlines
 * are open is this component's own state, a Set of question keys; the
 * pure helpers in questionView.js change and read it. With `print` every
 * outline is shown and there is no button: paper cannot be pressed.
 *
 * `questions`: { taught, beyond } from questionView.questionsOf; both empty
 * for a report from before LECTURE API v0.8, and then nothing is drawn.
 */

import { useState } from 'react';
import { SCOPE_LABEL, SCOPE_TITLE, outlineShown, toggleOutline } from './questionView.js';

function Question({ q, shown, onToggle, print }) {
  const outlineId = `lc-q-outline-${q.key}`;
  return (
    <li className="lc-q">
      <div className="lc-q-head">
        <span className="tk-mono lc-chip lc-q-level">{q.level}</span>
        <span className={`tk-mono lc-chip lc-q-${q.scope}`}>{SCOPE_LABEL[q.scope]}</span>
      </div>
      <p className="lc-q-text">{q.question}</p>
      {!print && (
        <button
          type="button"
          className="tk-mono tk-ghost lc-q-toggle"
          aria-expanded={shown}
          aria-controls={outlineId}
          onClick={onToggle}
        >
          {shown ? 'Hide answer outline' : 'Show answer outline'}
        </button>
      )}
      {shown && (
        <ul id={outlineId} className="lc-q-outline" aria-label="Answer outline">
          {q.keyPoints.map((p) => <li key={p}>{p}</li>)}
        </ul>
      )}
    </li>
  );
}

export default function ReportQuestions({ questions, print = false }) {
  // Every hook runs before any early return: React matches hooks by order.
  const [open, setOpen] = useState(() => new Set());
  if (questions.taught.length === 0 && questions.beyond.length === 0) return null;
  return (
    <div className="lc-questions" aria-label="Interview questions">
      <h4>Interview questions <span className="tk-mono lc-label">AI</span></h4>
      {['taught', 'beyond'].map((scope) => questions[scope].length > 0 && (
        <div key={scope} className="lc-q-list">
          <span className="tk-mono lc-label">{SCOPE_TITLE[scope]}</span>
          {questions[scope].map((group) => (
            <div key={group.concept} className="lc-q-concept">
              <h5>{group.concept}</h5>
              <ol>
                {group.items.map((q) => (
                  <Question
                    key={q.key}
                    q={q}
                    print={print}
                    shown={outlineShown(open, q.key, print)}
                    onToggle={() => setOpen((now) => toggleOutline(now, q.key))}
                  />
                ))}
              </ol>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
