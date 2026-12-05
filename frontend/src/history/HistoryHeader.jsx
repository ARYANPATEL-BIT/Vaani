/**
 * HistoryHeader -- the history screens' header, in the /talk and /observe
 * header's style: "File 004 — history / History." on the left. No step dial:
 * history has no steps.
 */

import { VaaniIcon } from '../components/brand/VaaniLogo.jsx';

export default function HistoryHeader() {
  return (
    <header className="tk-header lc-header hs-header">
      <div className="tk-brand">
        <span className="tk-phone-only tk-brand-mark" aria-hidden="true"><VaaniIcon size={28} ink="var(--tk-text)" paper="var(--tk-bg)" /></span>
        <span className="tk-mono tk-file tk-wide-only">File 004 — history</span>
        <span className="tk-cd tk-title">History<span className="tk-dot" aria-hidden="true">.</span></span>
      </div>
    </header>
  );
}
