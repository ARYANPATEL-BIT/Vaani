/**
 * ReportScreen -- the "Report" step: the lecture line, the verdict ("Late
 * by 4 min."), three numbers (length, coverage, questions), the tape strip,
 * then the report's sections, with the transcript in the right column.
 *
 * reportView.js and tapeStrip.js turn the server's report and the
 * transcript into what is drawn; nothing here computes a number. Every item
 * that points to a transcript line is a button: a click calls jump(id),
 * which sets `highlight`, and TranscriptView scrolls to that line and marks
 * it. highlight is { id, n }: n changes on every click, so clicking the
 * same item twice scrolls twice.
 */

import { Fragment, useMemo, useState } from 'react';
import { LECTURE_MAX_SPAN_MIN, LECTURE_TAPE_JOIN_MS } from '../config.js';
import LectureHeader from './LectureHeader.jsx';
import ReportSections from './ReportSections.jsx';
import ReportTopics from './ReportTopics.jsx';
import TapeStrip from './TapeStrip.jsx';
import TranscriptView from './TranscriptView.jsx';
import { LAMP } from './lectureContent.js';
import { buildReportView } from './reportView.js';
import { buildTapeStrip } from './tapeStrip.js';
import { formatHourMinute as hm, formatWhen } from './timeFormat.js';

/** "2 h 10 min" -> the numbers big and the units small, as in the other
 *  boxes. Each "number unit" pair is one unbreakable piece, so a narrow box
 *  wraps between "2 h" and "10 min", never inside them. */
function Duration({ text }) {
  // The space between two pairs sits outside them: the only place to break.
  return text.match(/[\d.]+ \S+/g).map((pair, i) => {
    const [n, unit] = pair.split(' ');
    return <Fragment key={pair}>{i > 0 && ' '}<span className="lc-dur">{n}<span> {unit}</span></span></Fragment>;
  });
}

function Stats({ stats }) {
  return (
    <dl className="lc-stats">
      <div>
        <dt className="tk-mono">Length</dt>
        <dd className="tk-cd"><Duration text={stats.actual} /><span className="lc-stat-of">/ {stats.scheduled}</span></dd>
      </div>
      <div>
        <dt className="tk-mono">Coverage</dt>
        <dd className="tk-cd">{stats.found ?? '–'}<span> / {stats.total ?? '–'} topics</span></dd>
      </div>
      <div className="lc-stats-ink">
        <dt className="tk-mono">Questions</dt>
        <dd className="tk-cd">{stats.questions ?? '–'}{stats.deferred !== null && <span> · {stats.deferred} deferred</span>}</dd>
      </div>
    </dl>
  );
}

export default function ReportScreen({ lecture, segments, error }) {
  const [highlight, setHighlight] = useState(null);
  const view = useMemo(() => buildReportView(lecture.report, segments, lecture.id, { maxOffMin: LECTURE_MAX_SPAN_MIN }), [lecture, segments]);
  const strip = useMemo(() => buildTapeStrip(lecture.report, segments, { joinGapMs: LECTURE_TAPE_JOIN_MS }), [lecture, segments]);
  const jump = (id) => setHighlight((h) => ({ id, n: (h?.n ?? 0) + 1 }));
  const { verdict } = view.headline;

  return (
    <>
      <LectureHeader step={3} lamp={LAMP.ready} />
      <div className="lc-body">
        <main className="lc-main lc-report">
          <div className="lc-verdict-row">
            <div>
              <span className="tk-mono lc-meta lc-line-block">
                {lecture.title} · {lecture.subject} · {lecture.audience} · {formatWhen(lecture.scheduled_start)},
                scheduled {hm(lecture.scheduled_start)}–{hm(lecture.scheduled_end)}
              </span>
              <h1 className={`tk-cd lc-h1 lc-verdict${verdict.long ? ' lc-verdict-long' : ''}`}>{verdict.lead} <span className="lc-red lc-verdict-accent">{verdict.accent}</span></h1>
            </div>
            <Stats stats={view.stats} />
          </div>
          {/* The report's note, with every report (contracts.md section 5). */}
          {view.note && <p className="tk-mono lc-note">{view.note}.</p>}
          {error && <p className="lc-alert" role="alert">{error}</p>}
          {view.sectionErrors.map((m) => <p key={m} className="lc-alert" role="alert">{m}</p>)}
          <TapeStrip strip={strip} onJump={jump} />
          <ReportTopics view={view} onJump={jump} />
          <ReportSections view={view} onJump={jump} />
        </main>
        <TranscriptView segments={segments} highlight={highlight} />
      </div>
    </>
  );
}
