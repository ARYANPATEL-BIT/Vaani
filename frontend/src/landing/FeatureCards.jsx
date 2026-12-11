/**
 * FeatureCards -- what is drawn inside the two feature cards
 * (FeatureSection.jsx). Both are pictures made of plain elements; all
 * the motion is CSS in sections.css.
 *
 * Timing: each piece gets its start time as the CSS variable --d (seconds
 * after the card starts playing). The times are in landingContent.js
 * (OBSERVE.card, INTERVIEW.card), so the order can be changed there.
 */

const at = (delayS) => ({ '--d': `${delayS}s` });
const box = ([left, width]) => ({ left: `${left}%`, width: `${width}%` });

/** The card's top line, as on the monitor: a label and a red tag. */
function Top({ card }) {
  return (
    <div className="lp-mono lp-monitor-top">
      <span>{card.label}</span>
      <span className="lp-monitor-tag">{card.tag}</span>
    </div>
  );
}

/** Observe: the recording strip fills, the report lines tick in one by
 *  one, then the two PDFs slide out. */
export function ObserveCard({ card }) {
  return (
    <>
      <Top card={card} />
      <div className="lp-fc-tape">
        <span className="lp-mono lp-fc-label">{card.tape}</span>
        <span className="lp-lane-track">
          <span className="lp-fc-fill" style={{ '--fill': `${card.fillS}s` }}>
            <span className="lp-fc-pause" style={box(card.pauseAt)} />
          </span>
        </span>
        <span className="lp-mono lp-fc-label">{card.length}</span>
      </div>
      <div className="lp-fc-report">
        <span className="lp-mono lp-fc-label">{card.report}</span>
        <ul className="lp-fc-lines">
          {card.lines.map((l) => (
            <li key={l.text} className="lp-fc-in lp-fc-line" style={at(l.delayS)}>
              <span className={l.flag ? 'lp-fc-tick lp-fc-flag' : 'lp-fc-tick'} />
              {l.text}
            </li>
          ))}
        </ul>
      </div>
      <div className="lp-fc-pdfs">
        {card.pdfs.map((p) => (
          <div key={p.name} className="lp-fc-pdf" style={at(p.delayS)}>
            <span className="lp-fc-pdf-lines" />
            <span className="lp-fc-pdf-name">{p.name}</span>
            <span className="lp-mono lp-fc-pdf-tag">{card.pdfTag}</span>
          </div>
        ))}
      </div>
    </>
  );
}

/** Interview: a question, a typed answer, a follow-up question, then the
 *  score ring fills and one correction appears. */
export function InterviewCard({ card }) {
  const { question, answer, followUp, score, correction } = card;
  return (
    <>
      <Top card={card} />
      <p className="lp-fc-in lp-fc-msg" style={at(question.delayS)}>
        <span className="lp-mono lp-fc-who">{card.asker}</span>{question.text}
      </p>
      <p className="lp-fc-in lp-fc-msg lp-fc-msg-you" style={at(answer.delayS)}>
        <span className="lp-mono lp-fc-who lp-fc-who-you">{card.you}</span>
        {/* Typing: the box is exactly as wide as the text (--n characters
            of a monospace font) and grows from 0 in --n jumps, one letter
            per jump. */}
        <span className="lp-fc-type"
          style={{ '--n': answer.text.length, '--d': `${answer.delayS}s`, '--type': `${answer.typeS}s` }}>
          {answer.text}
        </span>
      </p>
      <p className="lp-fc-in lp-fc-msg" style={at(followUp.delayS)}>
        <span className="lp-mono lp-fc-who">{card.asker} · {followUp.label}</span>{followUp.text}
      </p>
      <div className="lp-fc-result">
        {/* pathLength="100" makes the circle's outline 100 units long
            whatever its size, so the score in % is also the length to draw. */}
        <svg className="lp-fc-ring" viewBox="0 0 64 64">
          <circle cx="32" cy="32" r="27" pathLength="100" className="lp-fc-ring-bg" />
          <circle cx="32" cy="32" r="27" pathLength="100" className="lp-fc-ring-fill"
            style={{ '--score': score.pct, '--d': `${score.delayS}s`, '--fill': `${score.fillS}s` }} />
        </svg>
        <div className="lp-fc-in lp-fc-score" style={at(score.delayS)}>
          <span className="lp-mono lp-fc-label">{score.label}</span>
          <span className="lp-cd lp-fc-pct">{score.pct}%</span>
        </div>
        <p className="lp-fc-in lp-fc-fix" style={at(correction.delayS)}>
          <span className="lp-mono lp-fc-who">{correction.label}</span>{correction.text}
        </p>
      </div>
    </>
  );
}
