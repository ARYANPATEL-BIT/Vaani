/**
 * TapeStrip -- the report laid along the recording, as a dark tape (the
 * positions come from tapeStrip.js):
 *   pins above      one per question (red)
 *   the strip       topic blocks (numbered), "off the plan" (hatched),
 *                   silences (dark, dashed) and parts that could not be
 *                   transcribed (red hatch) laid over them
 *   marks below     one per louder moment (a triangle)
 *   playhead        a red line that sweeps the tape once (lectureMotion.css)
 *   ruler           time labels (every other one hidden on a narrow strip)
 * Each mark is a button with its own label (what and when), and a click
 * jumps the transcript to its line.
 */

import { TEXT } from './lectureContent.js';
import { formatMinutes } from './timeFormat.js';

function Mark({ item, onJump, className, style, children }) {
  const props = { className, style, title: item.label, 'aria-label': item.label };
  if (item.target == null) return <span {...props} role="img">{children}</span>;
  return <button type="button" {...props} onClick={() => onJump(item.target)}>{children}</button>;
}

export default function TapeStrip({ strip, onJump }) {
  const at = (x) => ({ left: `${x.leftPct}%` });
  const box = (x) => ({ left: `${x.leftPct}%`, width: `${x.widthPct}%` });
  return (
    <section className="lc-tapebox lc-strip" aria-label="The tape">
      <div className="tk-mono lc-tapebox-head">
        <span className="lc-tapebox-title">The tape · {formatMinutes(strip.totalMs / 60000)} · click any mark</span>
        <span aria-hidden="true" className="tk-wide-only">
          ▮ topic · ▨ off the plan · ■ silence · <span className="lc-red">▥ not transcribed · ● question</span> · ▲ louder
        </span>
      </div>
      <div className="lc-strip-pins">
        {strip.pins.map((p) => (
          <Mark key={p.key} item={p} onJump={onJump} className="lc-pin" style={at(p)}>
            <span className="lc-pin-head" /><span className="lc-pin-stem" />
          </Mark>
        ))}
      </div>
      <div className="lc-strip-band">
        {strip.blocks.map((b, i) => (
          <Mark key={b.key} item={b} onJump={onJump} style={{ ...box(b), animationDelay: `${i * 90}ms` }}
            className={`tk-mono lc-block lc-grow lc-block-${b.kind}${b.alt ? ' lc-alt' : ''}`}>{b.text}</Mark>
        ))}
        {strip.silences.map((s) => <Mark key={s.key} item={s} onJump={onJump} className="lc-block lc-block-silence" style={box(s)} />)}
        {strip.gaps.map((g) => <Mark key={g.key} item={g} onJump={onJump} className="lc-block lc-block-gap" style={box(g)} />)}
        {/* The red playhead: sweeps the tape once, then rests at its end. */}
        <span className="lc-sweep" aria-hidden="true" />
      </div>
      <div className="lc-strip-louds">
        {strip.louds.map((l) => (
          <Mark key={l.key} item={l} onJump={onJump} className="lc-loud" style={at(l)}>▲</Mark>
        ))}
      </div>
      <div className="lc-strip-ruler" aria-hidden="true">
        {strip.ticks.map((t) => (
          <span key={t.key} className={`tk-mono${t.minor ? ' lc-tick-minor' : ''}`} style={at(t)}>{t.label}</span>
        ))}
      </div>
      {strip.blocks.length === 0 && <p className="tk-mono lc-meta">{TEXT.report.noSpeech}</p>}
    </section>
  );
}
