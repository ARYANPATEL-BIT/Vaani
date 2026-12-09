/**
 * LectureForm -- "The plan.": title, subject, audience, expectations,
 * scheduled start and end, and "Topics to cover" (one row per topic: a name
 * and an optional "today's scope" note, e.g. "only the introduction today,
 * the rest next class"). No planned minutes: the report measures each
 * topic's time, and says a topic needed more only when concepts were left
 * out. The aside shows the cassette label, which writes itself from the
 * title as it is typed, the consent box and the buttons.
 *
 * Checked by lectureForm.js before anything is sent. Each problem shows
 * under its own field (red border, one sentence), and one line under the
 * buttons says how many there are and where. Start and end come filled in
 * (today, from the next 5 minutes, 50 minutes long); a start on another day
 * gets a note under the dates ("Planned for 2 Dec, 2 days ago") that does
 * not block anything. On success the lecture exists (status "recording")
 * and the page asks for its audio.
 */

import { useEffect, useRef, useState } from 'react';
import {
  LECTURE_MAX_EXPECTATIONS_CHARS, LECTURE_MAX_SCOPE_CHARS, LECTURE_MAX_SPAN_MIN, LECTURE_MAX_TOPICS, LECTURE_TOPIC_MIN_WORDS,
} from '../config.js';
import LectureHeader from './LectureHeader.jsx';
import TapeLabel from './TapeLabel.jsx';
import { createLecture } from './lectureApi.js';
import { LAMP, TEXT } from './lectureContent.js';
import {
  CONSENT_TEXT, emptyForm, emptyTopic, errorSummary, planDateNote, toPayload, topicNameWarning, validateLecture,
} from './lectureForm.js';

const T = TEXT.form;
const pad = (n) => String(n).padStart(2, '0');
const LIMITS = {
  maxSpanMin: LECTURE_MAX_SPAN_MIN,
  maxTopics: LECTURE_MAX_TOPICS,
  maxExpectations: LECTURE_MAX_EXPECTATIONS_CHARS,
  maxScope: LECTURE_MAX_SCOPE_CHARS,
};

function Field({ label, error, children }) {
  return (
    <label className="lc-field">
      <span className="tk-mono lc-label">{label}</span>
      {children}
      {error && <span className="tk-mono lc-err" role="alert">{error}</span>}
    </label>
  );
}

export default function LectureForm({ onCreated, onCancel }) {
  const [form, setForm] = useState(emptyForm);
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState(null);
  const [busy, setBusy] = useState(false);
  // Focus follows "+ Add topic": the new row's name box gets the cursor.
  // lastNameRef points at the last row's name input; prevCount remembers how
  // many rows the previous render had. It starts at the first render's count,
  // so the page load focuses nothing.
  const lastNameRef = useRef(null);
  const prevCount = useRef(form.topics.length);
  const rowCount = form.topics.length;
  // An effect runs after React has put the new row in the page, so the input
  // exists by then. Only a rise in the count focuses: removing a row (count
  // falls) or showing errors (count unchanged) leaves focus where it is.
  useEffect(() => {
    if (rowCount > prevCount.current) lastNameRef.current?.focus();
    prevCount.current = rowCount;
  }, [rowCount]);

  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });
  const setRow = (i, field) => (e) => setForm({
    ...form,
    topics: form.topics.map((t, n) => (n === i ? { ...t, [field]: e.target.value } : t)),
  });
  const addRow = () => setForm({ ...form, topics: [...form.topics, emptyTopic()] });
  const removeRow = (i) => setForm({ ...form, topics: form.topics.filter((_, n) => n !== i) });

  async function submit(e) {
    e.preventDefault();
    const { valid, errors: found } = validateLecture(form, LIMITS);
    setErrors(found);
    if (!valid) return;
    setBusy(true);
    setServerError(null);
    const res = await createLecture(toPayload(form));
    setBusy(false);
    if (res.error) setServerError(res.error);
    else onCreated(res.body.id);
  }

  const rowErrors = errors.rows ?? [];
  const warnings = form.topics.map((t) => topicNameWarning(t.name, LECTURE_TOPIC_MIN_WORDS));
  const bad = (msg) => (msg ? ' lc-bad' : '');
  const input = (field, type = 'text') => (
    <Field label={T.fields[field]} error={errors[field]}>
      <input className={`lc-input${bad(errors[field])}`} type={type} value={form[field]} onChange={set(field)} />
    </Field>
  );
  const summary = errorSummary(errors);
  const dateNote = planDateNote(form.start);

  return (
    <>
      <LectureHeader step={0} lamp={LAMP.offAir} />
      <form className="lc-body" onSubmit={submit} noValidate aria-labelledby="lc-form-title">
        <main className="lc-main">
          <div className="lc-title-row">
            <h1 id="lc-form-title" className="tk-cd lc-h1 lc-h1-md">{T.title}<span className="tk-dot">.</span></h1>
            <p className="tk-mono lc-lede lc-lede-right">{T.lede}</p>
          </div>
          <div className="lc-grid3">{input('title')}{input('subject')}{input('audience')}</div>
          <Field label={T.fields.expectations} error={errors.expectations}>
            <textarea className={`lc-input lc-textarea${bad(errors.expectations)}`} rows={3}
              maxLength={LECTURE_MAX_EXPECTATIONS_CHARS} placeholder={T.expectationsExample}
              value={form.expectations} onChange={set('expectations')} />
          </Field>
          <Field label={T.reportLanguage}>
            <select className="lc-input" value={form.reportLanguage} onChange={set('reportLanguage')}
              aria-describedby="lc-language-note">
              {T.reportLanguages.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select>
            <span id="lc-language-note" className="tk-mono lc-note">{T.reportLanguageNote}</span>
          </Field>
          <div className="lc-grid3">
            {input('start', 'datetime-local')}
            {input('end', 'datetime-local')}
          </div>
          {/* Not an error, so not red and not role=alert. Always in the page,
              empty when the start is today: a screen reader only announces
              changes inside a live region that already exists. */}
          <p className="tk-mono lc-meta lc-date-note" aria-live="polite">{dateNote}</p>
          <section aria-labelledby="lc-order-title">
            <div className="lc-section-head lc-section-head-plain">
              <h2 id="lc-order-title" className="tk-cd lc-h2">{T.order}</h2>
              <span className="tk-mono lc-count">{T.topics(form.topics.length)}</span>
            </div>
            {errors.topics && <p className="tk-mono lc-err" role="alert">{errors.topics}</p>}
            <p className="tk-mono lc-note">{T.topicExample}</p>
            <ol className="lc-order">
              {form.topics.map((t, i) => (
                // The row's position is its identity: rows are only added or removed, never reordered.
                <li key={i} className="lc-order-row">
                  <span className="tk-cd lc-order-no">{pad(i + 1)}</span>
                  <div className="lc-field">
                    <input className={`lc-input${bad(rowErrors[i]?.name)}`} aria-label={T.topicName(i + 1)}
                      ref={i === rowCount - 1 ? lastNameRef : undefined} value={t.name} onChange={setRow(i, 'name')} />
                    {rowErrors[i]?.name && <span className="tk-mono lc-err" role="alert">{rowErrors[i].name}</span>}
                    {/* A warning, not an error: muted, not role=alert, and the form still submits. */}
                    {warnings[i] && <span className="tk-mono lc-note">{warnings[i]}</span>}
                  </div>
                  <div className="lc-field">
                    <input className={`lc-input lc-input-mono${bad(rowErrors[i]?.scope)}`} aria-label={T.topicScope(i + 1)}
                      maxLength={LECTURE_MAX_SCOPE_CHARS} placeholder={T.scopeExample} value={t.scope} onChange={setRow(i, 'scope')} />
                    {rowErrors[i]?.scope && <span className="tk-mono lc-err" role="alert">{rowErrors[i].scope}</span>}
                  </div>
                  <button type="button" className="lc-x" onClick={() => removeRow(i)} aria-label={T.remove(i + 1)}>×</button>
                </li>
              ))}
            </ol>
            {form.topics.length < LECTURE_MAX_TOPICS
              ? <button type="button" className="tk-mono lc-text-btn lc-add" onClick={addRow}>{T.add}</button>
              : <p className="tk-mono lc-note">{T.full(LECTURE_MAX_TOPICS)}</p>}
          </section>
        </main>
        <aside className="lc-aside" aria-label={T.label}>
          <h2 className="tk-cd lc-h2">{T.label}</h2>
          <TapeLabel form={form} />
          <p className="tk-mono lc-meta">{T.labelHint}</p>
          <label className={`lc-consent${bad(errors.consent)}`}>
            <input type="checkbox" checked={form.consent} onChange={(e) => setForm({ ...form, consent: e.target.checked })} />
            <span>{CONSENT_TEXT}</span>
          </label>
          {errors.consent && <span className="tk-mono lc-err" role="alert">{errors.consent}</span>}
          <div className="lc-buttons">
            <button type="button" className="tk-mono tk-ghost lc-btn" onClick={onCancel}>{T.cancel}</button>
            <button type="submit" className="tk-mono tk-big lc-btn" disabled={busy}>{busy ? T.creating : T.create}</button>
          </div>
          {summary && <p className="tk-mono lc-err lc-summary">{summary}</p>}
          {serverError && <p className="lc-alert" role="alert">{serverError}</p>}
        </aside>
      </form>
    </>
  );
}
