/**
 * UploadPanel -- the "Tape" step when sending a finished recording: a drop
 * zone, the chosen file with its progress bar, and the deck (fast reels
 * while the file is being sent).
 *
 * The drop zone is a <label> with the real file <input> stretched over it,
 * invisible: a browser accepts a dropped file on a file input, so drag and
 * drop works with no drag code of our own, and a click opens the picker.
 *
 * The file goes in ONE request (lectureApi.js uploadRecording, which reports
 * progress). When it is fully received the lecture is finished at once, so
 * the page moves on to "processing".
 *
 * "Recording started at" is optional. A file says how long the recording
 * is, not when it began, so without it the report cannot tell whether the
 * class started on time. Filled in, it goes along as recording_started_at;
 * empty, nothing is sent and the report leaves punctuality out.
 *
 * "Which topics did you complete?" (CompletionChecklist, LECTURE API v0.9)
 * is on the form too: the answer goes with finish, so the analysis never
 * waits for it. Nothing ticked means every topic continues next class.
 */

import { useState } from 'react';
import { LECTURE_UPLOAD_ACCEPT } from '../config.js';
import cassetteUrl from '../assets/lecture/cassette.webp';
import CompletionChecklist from './CompletionChecklist.jsx';
import Deck from './Deck.jsx';
import LectureHeader from './LectureHeader.jsx';
import PlanAside, { SourceToggle } from './PlanAside.jsx';
import { completionBody, emptyChoice } from './completion.js';
import { finishLecture, uploadRecording } from './lectureApi.js';
import { LAMP, TEXT } from './lectureContent.js';

const T = TEXT.upload;
const MB = 1024 * 1024;
const mb = (bytes) => Math.round(bytes / MB);
// ".mp3,.wav,audio/*" -> "mp3 · wav": only the file endings, for the hint.
const FORMATS = LECTURE_UPLOAD_ACCEPT.split(',').filter((x) => x.startsWith('.')).map((x) => x.slice(1)).join(' · ');

export default function UploadPanel({ lecture, source, onSource, onFinished }) {
  const [file, setFile] = useState(null);
  const [progress, setProgress] = useState(null); // 0..1, null before sending
  const [error, setError] = useState(null);
  const [startedAt, setStartedAt] = useState(''); // datetime-local value, '' = not given
  const [choice, setChoice] = useState(() => emptyChoice(lecture.topics)); // completed?
  const busy = progress !== null;

  async function send() {
    setError(null);
    setProgress(0);
    const up = await uploadRecording(lecture.id, file, {
      onProgress: setProgress, recordingStartedAt: startedAt || undefined,
    });
    if (up.error) {
      setProgress(null);
      setError(up.error);
      return;
    }
    const done = await finishLecture(lecture.id, { completion: completionBody(choice) });
    if (done.error) {
      setProgress(null);
      setError(done.error);
      return;
    }
    onFinished();
  }

  const pct = Math.round((progress ?? 0) * 100);
  const sentMb = file ? mb(file.size * (progress ?? 0)) : 0;
  return (
    <>
      <LectureHeader step={1} lamp={busy ? LAMP.sending : LAMP.offAir} />
      <div className="lc-body">
        <main className="lc-main">
          <div className="lc-bar-row">
            <SourceToggle source={source} onSource={onSource} disabled={busy} />
            <span className="tk-mono lc-meta">{FORMATS}</span>
          </div>
          <h1 className="tk-cd lc-h1">{T.title}<span className="tk-dot">.</span></h1>
          <div className="lc-upload-grid">
            <div className="lc-upload-col">
              {/* The cassette drops in once when this panel mounts (lectureMotion.css).
                  Nothing here changes its class, so re-renders never replay it. */}
              <label className={`lc-drop${busy ? ' lc-drop-busy' : ''}`}>
                <img src={cassetteUrl} alt="" className="lc-drop-cassette" />
                <span className="tk-mono lc-drop-text">{T.drop} <u>{T.choose}</u></span>
                <input type="file" accept={LECTURE_UPLOAD_ACCEPT} aria-label={T.file} disabled={busy}
                  onChange={(e) => { setFile(e.target.files[0] ?? null); setError(null); }} />
              </label>
              <label className="lc-field">
                <span className="tk-mono lc-label">{T.startedAt}</span>
                <input className="lc-input lc-input-mono" type="datetime-local" value={startedAt} disabled={busy}
                  aria-describedby="lc-started-hint" onChange={(e) => setStartedAt(e.target.value)} />
                <span id="lc-started-hint" className="tk-mono lc-meta">{T.startedHint}</span>
              </label>
              <CompletionChecklist topics={lecture.topics} choice={choice} onChange={setChoice} disabled={busy} />
              {file && (
                <div className="lc-file">
                  <div className="lc-file-head">
                    <span className="tk-cd lc-file-name">{file.name}</span>
                    <span className="tk-mono lc-meta">{mb(file.size)} MB</span>
                  </div>
                  {busy ? (
                    <>
                      <div className="lc-progress" role="progressbar" aria-label={T.progress}
                        aria-valuenow={pct} aria-valuemin="0" aria-valuemax="100">
                        <span className="lc-progress-fill" style={{ width: `${pct}%` }} />
                        <span className="lc-progress-head" style={{ left: `${pct}%` }} />
                      </div>
                      <div className="tk-mono lc-file-foot">
                        <span>{progress < 1 ? T.sent(pct, sentMb, mb(file.size)) : T.received}</span>
                        <span className="lc-meta">{T.then}</span>
                      </div>
                    </>
                  ) : (
                    <button type="button" className="tk-mono tk-big lc-btn" onClick={send}>{T.send}</button>
                  )}
                </div>
              )}
              {error && <p className="lc-alert" role="alert">{error}</p>}
              <p className="tk-mono lc-meta">{T.how}</p>
            </div>
            <Deck state={busy ? 'fast' : 'idle'} counter={busy ? `${sentMb}MB` : '--- ---'}
              label={busy ? 'Tape deck, sending' : 'Tape deck, waiting'} className="lc-deck-upload-size" />
          </div>
        </main>
        <PlanAside topics={lecture.topics} note={TEXT.aside.upload} />
      </div>
    </>
  );
}
