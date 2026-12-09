/**
 * SectionErrors -- the report page's failed parts (reportErrors.js): one
 * line each, "<part>: this part couldn't be generated for this lecture.",
 * and the server's technical text behind a small "Details" toggle.
 *
 * <details> is the browser's own disclosure widget: closed by default, its
 * <summary> is a real button for the keyboard and screen readers, and no
 * state is needed here. The print views never draw this (printView.js).
 */

import { PART_FAILED } from './reportErrors.js';

export default function SectionErrors({ parts }) {
  if (parts.length === 0) return null;
  return (
    <div className="lc-part-errors" role="alert">
      {parts.map((p) => (
        <div key={p.key} className="lc-alert lc-part-error">
          <p>{p.part}: {PART_FAILED}</p>
          <details className="lc-part-details">
            <summary className="tk-mono">Details</summary>
            <p className="tk-mono lc-meta">{p.detail}</p>
          </details>
        </div>
      ))}
    </div>
  );
}
