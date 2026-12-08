/**
 * CompletionChecklist -- "Which topics did you complete?": one checkbox per
 * planned topic (LECTURE API v0.9). Ticked: completed, so its notes add
 * "important for interviews" and its questions cover the whole topic.
 * Unticked: continues next class, so its questions stay on what was taught.
 *
 * Two places use it:
 *   UploadPanel     inside the upload form; the answer goes with finish.
 *   CompletionCard  (below) on the Processing screen after a live
 *                   recording, with Save and Skip and the countdown to the
 *                   moment the server stops waiting.
 * `choice`: one boolean per topic (completion.js); the parent owns it.
 */

import { useEffect, useState } from 'react';
import { answerCompletion } from './lectureApi.js';
import {
  completionBody, emptyChoice, formatLeft, secondsLeft, toggleTopic,
} from './completion.js';
import { TEXT } from './lectureContent.js';

const T = TEXT.completion;

export default function CompletionChecklist({ topics, choice, onChange, disabled }) {
  return (
    <fieldset className="lc-complete" disabled={disabled}>
      <legend className="tk-mono lc-label">{T.question}</legend>
      <p className="tk-mono lc-meta">{T.hint}</p>
      {topics.map((t) => (
        <label key={t.idx} className="lc-complete-row">
          <input type="checkbox" checked={choice[t.idx]} onChange={() => onChange(toggleTopic(choice, t.idx))} />
          <span>{t.name}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** After a live recording: the checklist, Save, Skip, and the countdown. */
export function CompletionCard({ lecture, onAnswered }) {
  const [choice, setChoice] = useState(() => emptyChoice(lecture.topics));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [now, setNow] = useState(() => Date.now());

  // Redraw once a second so the countdown moves; cleared when the card goes.
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  async function send(body) {
    setBusy(true);
    setError(null);
    const res = await answerCompletion(lecture.id, body);
    setBusy(false);
    // 409: the wait already ended (the timeout won); the page moves on anyway.
    if (res.error && res.status !== 409) setError(res.error);
    else onAnswered();
  }

  const left = secondsLeft(lecture.completion.deadline, now);
  return (
    <section className="lc-complete-card" aria-label={T.question}>
      <CompletionChecklist topics={lecture.topics} choice={choice} onChange={setChoice} disabled={busy} />
      <div className="lc-complete-actions">
        <button type="button" className="tk-mono tk-big lc-btn" disabled={busy} onClick={() => send(completionBody(choice))}>{T.save}</button>
        <button type="button" className="tk-mono tk-ghost lc-btn" disabled={busy} onClick={() => send({ skip: true })}>{T.skip}</button>
      </div>
      <p className="tk-mono lc-meta" aria-live="polite">{T.countdown(formatLeft(left))}</p>
      {error && <p className="lc-alert" role="alert">{error}</p>}
    </section>
  );
}
