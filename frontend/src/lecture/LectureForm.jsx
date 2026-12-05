/**
 * LectureForm -- "The plan.": title, subject, audience, scheduled start and
 * end, the planned-minutes bar, and the running order (one row per topic:
 * a name and planned minutes). The aside shows the cassette label, which
 * writes itself from the title as it is typed, the consent box and the
 * buttons.
 *
 * Checked by lectureForm.js before anything is sent. Each problem shows
 * under its own field (red border, one sentence), and one line under the
 * buttons says how many there are and where. Start and end come filled in
 * (today, from the next 5 minutes, 50 minutes long); a start on another day
 * gets a note under the dates ("Planned for 2 Dec, 2 days ago") that does
 * not block anything. On success the lecture exists
 * (status "recording") and the page asks for its audio.
 */

import { useState } from 'react';
import { LECTURE_MAX_SPAN_MIN, LECTURE_TOPIC_MIN_WORDS } from '../config.js';
import cassetteUrl from '../assets/lecture/cassette.webp';
import LectureHeader from './LectureHeader.jsx';
import { createLecture } from './lectureApi.js';
import { LAMP, TEXT } from './lectureContent.js';
import {
  CONSENT_TEXT, emptyForm, errorSummary, planDateNote, plannedMinutes, toPayload, topicNameWarning, validateLecture,
} from './lectureForm.js';

const T = TEXT.form;
const pad = (n) => String(n).padStart(2, '0');

function Field({ label, error, children }) {
  return (
    <label className="lc-field">
      <span className="tk-mono lc-label">{label}</span>
      {children}
      {error && <span className="tk-mono lc-err" role="alert">{error}</span>}
    </label>
  );
}

/** The planned-minutes bar: one block per topic, as wide as its share of
 *  the scheduled time (or of the plan, if the plan is longer). */
function PlanBar({ form }) {
  const { planned, scheduled } = plannedMinutes(form);
  const scale = Math.max(planned, scheduled ?? 0) || 1;
  return (
    <div className="lc-field">
      <span className="tk-mono lc-label">{T.planned(planned, scheduled)}</span>
      <div className="lc-planbar" aria-hidden="true">
        {form.topics.map((t, i) => {
          const m = Number(t.minutes);
          if (!(m > 0)) return null;
          return (
            <span key={i} className={`tk-mono lc-planbar-block lc-grow${i % 2 ? ' lc-alt' : ''}`}
              style={{ width: `${(m / scale) * 100}%`, animationDelay: `${i * 120}ms` }} title={`Topic ${i + 1}`}>{pad(i + 1)}</span>
          );
        })}
      </div>
    </div>
  );
}

function TapeLabel({ form }) {
  const day = form.start ? new Date(form.start).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : '';
  const meta = [form.subject, form.audience, day].filter((x) => x.trim()).join(' · ');
  return (
    <div className="lc-label-tape" aria-hidden="true">
      <img src={cassetteUrl} alt="" />
      <span className="tk-cd lc-label-title">{form.title.trim() || T.untitled}</span>
      <span className="tk-mono lc-label-meta">{meta}</span>
    </div>
  );
}

export default function LectureForm({ onCreated, onCancel }) {
  const [form, setForm] = useState(emptyForm);
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState(null);
  const [busy, setBusy] = useState(false);

  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });
  const setRow = (i, field) => (e) => setForm({
    ...form,
    topics: form.topics.map((t, n) => (n === i ? { ...t, [field]: e.target.value } : t)),
  });
  const addRow = () => setForm({ ...form, topics: [...form.topics, { name: '', minutes: '' }] });
  const removeRow = (i) => setForm({ ...form, topics: form.topics.filter((_, n) => n !== i) });

  async function submit(e) {
    e.preventDefault();
    const { valid, errors: found } = validateLecture(form, { maxSpanMin: LECTURE_MAX_SPAN_MIN });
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
          <div className="lc-grid3">
            {input('start', 'datetime-local')}
            {input('end', 'datetime-local')}
            <PlanBar form={form} />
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
                      value={t.name} onChange={setRow(i, 'name')} />
                    {rowErrors[i]?.name && <span className="tk-mono lc-err" role="alert">{rowErrors[i].name}</span>}
                    {/* A warning, not an error: muted, not role=alert, and the form still submits. */}
                    {warnings[i] && <span className="tk-mono lc-note">{warnings[i]}</span>}
                  </div>
                  <div className="lc-field">
                    <input className={`lc-input lc-input-mono${bad(rowErrors[i]?.minutes)}`} aria-label={T.topicMinutes(i + 1)}
                      type="number" min="1" step="any" placeholder={T.min} value={t.minutes} onChange={setRow(i, 'minutes')} />
                    {rowErrors[i]?.minutes && <span className="tk-mono lc-err" role="alert">{rowErrors[i].minutes}</span>}
                  </div>
                  <button type="button" className="lc-x" onClick={() => removeRow(i)} aria-label={T.remove(i + 1)}>×</button>
                </li>
              ))}
            </ol>
            <button type="button" className="tk-mono lc-text-btn lc-add" onClick={addRow}>{T.add}</button>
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
