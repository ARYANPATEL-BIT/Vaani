/**
 * SetupScreen -- setting up an interview, in two steps on one screen:
 *   pick       my lectures (PickList.jsx): tick one or more, at most
 *              INTERVIEW_MAX_LECTURES; lectures that cannot be asked about
 *              are greyed out with the server's reason. From the first
 *              pick, the clipboard (ClipPanel.jsx) beside the list shows
 *              the running order; its x unticks a lecture too.
 *   settings   number of questions, difficulty, answer language, voice or
 *              text (SettingsForm.jsx), then "Create interview"
 * The ticked lectures and the settings live here, so going back from the
 * settings to the list keeps both. The rules are in setup.js.
 * Next and Back replace the button that had focus, so focus moves to the
 * new step's title (its <h1>, tabIndex -1): a keyboard or screen-reader
 * user lands at the top of the new step, not at the top of the page.
 *
 * When the server refuses Create (a lecture no longer selectable...), Back
 * reads the list again (`version`), so the rows show the server's present
 * reasons, and picks that can no longer be made are dropped
 * (keepSelectable).
 *
 * Create sends POST /api/interviews; the server answers 202 with the new
 * id at once and plans the questions in the background, so the page moves
 * straight to /interview?id=<id> (onCreated), which shows "Planning".
 */

import { useEffect, useRef, useState } from 'react';
import { INTERVIEW_MAX_LECTURES, INTERVIEW_MAX_QUESTIONS, INTERVIEW_MIN_QUESTIONS } from '../config.js';
import useReducedMotion from '../landing/useReducedMotion.js';
import LectureHeader from '../lecture/LectureHeader.jsx';
import ClipPanel from './ClipPanel.jsx';
import PickList from './PickList.jsx';
import SettingsForm from './SettingsForm.jsx';
import { createInterview, listPickable } from './interviewApi.js';
import { DEFAULT_SETTINGS, HEADER, LAMP, STEPS } from './interviewContent.js';
import { stepFor } from './interviewState.js';
import { checkSettings, createPayload, keepSelectable, pickerRows } from './setup.js';

const LIMITS = {
  maxLectures: INTERVIEW_MAX_LECTURES,
  minQuestions: INTERVIEW_MIN_QUESTIONS,
  maxQuestions: INTERVIEW_MAX_QUESTIONS,
};

export default function SetupScreen({ onCreated }) {
  const [stage, setStage] = useState('pick'); // pick | settings
  const [rows, setRows] = useState(null);
  const [selected, setSelected] = useState([]);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [errors, setErrors] = useState({}); // the form's own checks, per field
  const [error, setError] = useState(null); // the server's answer
  const [sending, setSending] = useState(false);
  const [version, setVersion] = useState(0); // +1: read the list again
  // The lecture whose x on the clipboard is hovered or focused: its row in
  // the list is outlined too, so the student sees which one would go.
  const [hotId, setHotId] = useState(null);
  const reduced = useReducedMotion();
  const mainRef = useRef(null);
  const focusTitle = useRef(false); // set by Next and Back, never on first render

  useEffect(() => {
    if (!focusTitle.current) return;
    focusTitle.current = false;
    mainRef.current?.querySelector('h1')?.focus();
  }, [stage]);

  function go(next) {
    setError(null);
    focusTitle.current = true;
    setStage(next);
  }

  useEffect(() => {
    let stop = false; // the page was left before the answer came
    listPickable().then((res) => {
      if (stop) return;
      if (res.error) { setError(res.error); return; }
      const next = pickerRows(res.body);
      setRows(next);
      setSelected((picked) => keepSelectable(picked, next));
    });
    return () => { stop = true; };
  }, [version]);

  async function create() {
    const form = { lectureIds: selected, ...settings };
    const found = checkSettings(form, LIMITS);
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    setError(null); // the last refusal no longer applies to this try
    setSending(true);
    const res = await createInterview(createPayload(form));
    setSending(false);
    // A refusal (too much material, a lecture no longer selectable...) is
    // the server's own sentence; the form keeps everything as it was.
    if (res.error) setError(res.error);
    else onCreated(res.body.id);
  }

  const picking = stage === 'pick';
  const lamp = picking && selected.length > 0 ? LAMP.picked : LAMP[stage];

  return (
    <>
      <LectureHeader text={HEADER} steps={STEPS} step={stepFor(stage)} lamp={lamp} />
      <div className={`lc-body${picking ? ' iv-pick-body' : ''}`}>
        <main className="lc-main" ref={mainRef}>
          {picking ? (
            <PickList rows={rows} selected={selected} onSelected={setSelected} limits={LIMITS}
              error={error} hotId={hotId} />
          ) : (
            <SettingsForm rows={rows} selected={selected} settings={settings}
              // A change clears the old complaints: they are checked again on Create.
              onSettings={(next) => { setSettings(next); setErrors({}); }}
              limits={LIMITS} errors={errors} error={error} sending={sending}
              onBack={() => {
                // A refusal from the server: the list may have changed since it was read.
                if (error) setVersion((v) => v + 1);
                go('pick');
              }} onCreate={create} />
          )}
        </main>
        {picking && rows && (
          <ClipPanel rows={rows} selected={selected} reduced={reduced} hotId={hotId} onHot={setHotId}
            onRemove={(id) => setSelected((picked) => picked.filter((x) => x !== id))}
            onNext={() => go('settings')} />
        )}
      </div>
    </>
  );
}
