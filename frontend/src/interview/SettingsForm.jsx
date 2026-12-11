/**
 * SettingsForm -- the setup's second step: which lectures were picked (a
 * line), then the five settings, each in its own card:
 *   number of questions  5 to 15 (a number field; checkSettings in setup.js
 *                        says what is wrong beside it)
 *   difficulty           easy, medium, hard or mixed
 *   answer language      English, Hindi or Hinglish (the interviewer speaks
 *                        English; this changes recognition and scoring only)
 *   answer by            voice or text
 *   follow-up questions  on (default) or off: may the interviewer ask one
 *                        follow-up on a partial answer
 * The four choices are the /talk segmented buttons (tk-seg, aria-pressed).
 */

import { DIFFICULTIES, FOLLOW_UPS, INPUTS, LANGUAGES, TEXT } from './interviewContent.js';

const T = TEXT.settings;

/** One row of segmented buttons; the pressed one is the value. Its note
 *  and error are tied to the group (aria-describedby), so a screen reader
 *  reads them with the group's name. `id`: the ids' prefix. */
function Choice({ id, label, options, value, onChange, error, note }) {
  const described = [note && `${id}-note`, error && `${id}-err`].filter(Boolean).join(' ') || undefined;
  return (
    <div className="iv-card" role="group" aria-label={label} aria-describedby={described}>
      <span className="tk-mono lc-label">{label}</span>
      <div className="tk-seg iv-seg">
        {options.map((o) => (
          <button key={String(o.id)} type="button" className="tk-mono tk-seg-btn" aria-pressed={value === o.id}
            onClick={() => onChange(o.id)}>{o.label}</button>
        ))}
      </div>
      {note && <span id={`${id}-note`} className="tk-mono lc-meta">{note}</span>}
      {error && <span id={`${id}-err`} className="tk-mono lc-err">{error}</span>}
    </div>
  );
}

export default function SettingsForm({
  rows, selected, settings, onSettings, limits, errors, error, sending, onBack, onCreate,
}) {
  const set = (key) => (value) => onSettings({ ...settings, [key]: value });
  const titles = rows.filter((r) => selected.includes(r.id)).map((r) => r.title);

  return (
    <>
      <button type="button" className="tk-mono tk-ghost lc-btn iv-back" onClick={onBack}>{T.back}</button>
      <span className="tk-mono lc-meta">{titles.join(' · ')}</span>
      <div className="lc-title-row">
        <h1 className="tk-cd lc-h1 lc-h1-md" tabIndex={-1}>{T.title}<span className="tk-dot">.</span></h1>
      </div>
      {errors.lectures && <p className="lc-alert" role="alert">{errors.lectures}</p>}
      <div className="iv-settings">
        <div className="iv-card">
          <label className="tk-mono lc-label" htmlFor="iv-count">{T.count}</label>
          <input id="iv-count" className={`lc-input lc-input-mono iv-count${errors.questionCount ? ' lc-bad' : ''}`}
            type="number" inputMode="numeric" min={limits.minQuestions} max={limits.maxQuestions} step={1}
            value={settings.questionCount} onChange={(e) => set('questionCount')(e.target.value)}
            aria-invalid={Boolean(errors.questionCount)} aria-describedby="iv-count-note" />
          <span id="iv-count-note" className={`tk-mono ${errors.questionCount ? 'lc-err' : 'lc-meta'}`}>
            {errors.questionCount ?? `${limits.minQuestions} to ${limits.maxQuestions}`}
          </span>
        </div>
        <Choice id="iv-difficulty" label={T.difficulty} options={DIFFICULTIES} value={settings.difficulty}
          onChange={set('difficulty')} error={errors.difficulty} />
        <Choice id="iv-language" label={T.language} options={LANGUAGES} value={settings.answerLanguage}
          onChange={set('answerLanguage')} error={errors.answerLanguage} note={T.languageNote} />
        <Choice id="iv-input" label={T.input} options={INPUTS} value={settings.input}
          onChange={set('input')} error={errors.input} />
        <Choice id="iv-follow-ups" label={T.followUps} options={FOLLOW_UPS} value={settings.followUps}
          onChange={set('followUps')} note={T.followUpsNote} />
      </div>
      {error && <p className="lc-alert" role="alert">{error}</p>}
      <div className="lc-buttons iv-bar">
        <button type="button" className="tk-mono tk-big lc-btn" disabled={sending} onClick={onCreate}>
          {sending ? T.creating : T.create}
        </button>
      </div>
    </>
  );
}
