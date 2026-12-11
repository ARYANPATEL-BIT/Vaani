/**
 * SectionErrors -- the report page's failed parts (reportErrors.js): one
 * plain line each, e.g. 'Study notes for "Friction" couldn't be made right
 * now. This is usually temporary.'
 *
 * The server's technical text is never drawn. It goes to console.debug
 * (plainError.js), once per report: `parts` is built inside the report
 * page's useMemo, so it is a new array only when the report changes.
 * The print views never draw this (PrintReport.jsx leaves failed parts out).
 */

import { useEffect } from 'react';
import { logRaw } from '../api/plainError.js';
import { partFailed } from './reportErrors.js';

export default function SectionErrors({ parts }) {
  useEffect(() => {
    parts.forEach((p) => logRaw(`report part failed (${p.key})`, p.detail));
  }, [parts]);

  if (parts.length === 0) return null;
  return (
    <div className="lc-part-errors" role="alert">
      {parts.map((p) => (
        <div key={p.key} className="lc-alert lc-part-error">
          <p>{partFailed(p.part)}</p>
        </div>
      ))}
    </div>
  );
}
