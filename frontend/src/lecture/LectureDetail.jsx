/**
 * LectureDetail -- one lecture, drawn by its status (docs/contracts.md section 5):
 *   recording   created, no audio yet  -> record here or upload a file
 *               (RecorderPanel.jsx / UploadPanel.jsx, switched by SourceToggle)
 *   processing  chunks are transcribed, then analysed -> ProcessingScreen.jsx,
 *               asking again every LECTURE_POLL_MS
 *   ready       the report and the transcript -> ReportScreen.jsx
 *   failed      the server's error text -> FailedScreen.jsx
 *
 * Polling is a chain of timeouts that stops when the status settles or the
 * page is left (the `stop` flag, set by the effect's cleanup). While
 * processing, each tick also reads the transcript (it grows as chunks are
 * transcribed), so the "transcript so far" can show it.
 */

import { useCallback, useEffect, useState } from 'react';
import { LECTURE_POLL_MS } from '../config.js';
import LectureHeader from './LectureHeader.jsx';
import FailedScreen from './FailedScreen.jsx';
import ProcessingScreen from './ProcessingScreen.jsx';
import RecorderPanel from './RecorderPanel.jsx';
import ReportScreen from './ReportScreen.jsx';
import UploadPanel from './UploadPanel.jsx';
import { getLecture, getTranscript } from './lectureApi.js';
import { LAMP, TEXT } from './lectureContent.js';

export default function LectureDetail({ id, onBack, onNew }) {
  const [lecture, setLecture] = useState(null);
  const [segments, setSegments] = useState([]);
  const [error, setError] = useState(null);
  const [source, setSource] = useState('record'); // record | upload
  const status = lecture?.status;

  const load = useCallback(async () => {
    const res = await getLecture(id);
    if (res.error) setError(res.error);
    else { setError(null); setLecture(res.body); }
    const now = res.body?.status;
    if (now === 'processing' || now === 'ready') {
      const tr = await getTranscript(id);
      if (!tr.error) setSegments(tr.body);
      else if (now === 'ready') setError(tr.error);
    }
    return now;
  }, [id]);

  // First load, then every LECTURE_POLL_MS while the lecture is processing.
  useEffect(() => {
    let stop = false;
    let timer;
    async function tick() {
      const now = await load();
      if (!stop && now === 'processing') timer = setTimeout(tick, LECTURE_POLL_MS);
    }
    if (status === undefined || status === 'processing') tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [load, status]);

  if (!lecture) {
    return (
      <>
        <LectureHeader step={null} lamp={LAMP.offAir} />
        <main className="lc-main">
          <button type="button" className="tk-mono lc-text-btn" onClick={onBack}>{TEXT.back}</button>
          {error ? <p className="lc-alert" role="alert">{error}</p> : <p className="tk-mono lc-lede">{TEXT.loading}</p>}
        </main>
      </>
    );
  }

  const shared = { lecture, error, onBack };
  if (status === 'recording') {
    const Panel = source === 'upload' ? UploadPanel : RecorderPanel;
    return <Panel {...shared} source={source} onSource={setSource} onFinished={load} />;
  }
  if (status === 'processing') return <ProcessingScreen {...shared} segments={segments} onAnswered={load} />;
  if (status === 'failed') return <FailedScreen {...shared} onNew={onNew} />;
  return <ReportScreen {...shared} segments={segments} />;
}
