/**
 * HistoryLists -- the history page's two tabs, Conversations and Lectures,
 * newest first, one page at a time ("Show more" asks for the next page).
 * A row opens its conversation or lecture; Delete asks inside the row first
 * ("Delete it? Keep / Delete"), as the lecture list does, because nothing
 * deleted can be brought back. One line under the title says conversations
 * are saved to the account and can be deleted.
 *
 * Each tab loads its own pages (GET /api/history?kind=...&offset=...); a
 * delete loads the tab again from the start, so the counts stay true. The
 * page mounts one HistoryLists per tab (key={tab}), so a tab starts empty.
 */

import { useEffect, useState } from 'react';
import { deleteLecture } from '../lecture/lectureApi.js';
import HistoryHeader from './HistoryHeader.jsx';
import { deleteConversation, listHistory } from './historyApi.js';
import { PRIVACY_NOTE, TABS, conversationRow, lectureRow, nextOffset } from './historyView.js';

function DeleteButtons({ name, asking, onAsk, onKeep, onDelete }) {
  if (!asking) {
    return <button type="button" className="tk-mono lc-text-btn" onClick={onAsk} aria-label={`Delete ${name}`}>Delete</button>;
  }
  return (
    <div role="alertdialog" aria-label={`Delete ${name}?`} className="tk-mono lc-confirm">
      <span>Delete it? It cannot be brought back.</span>
      {/* Focus starts on Keep: Enter by mistake keeps it. */}
      <button type="button" className="tk-mono tk-pill lc-pill-sm" autoFocus onClick={onKeep}>Keep</button>
      <button type="button" className="tk-mono lc-pill-sm lc-pill-ink" onClick={onDelete}>Delete</button>
    </div>
  );
}

export default function HistoryLists({ tab, onTab, onOpenConversation, onOpenLecture }) {
  const [page, setPage] = useState(null); // { items, total, next } for this tab
  const [error, setError] = useState(null);
  const [asking, setAsking] = useState(null); // id of the row asking "delete it?"
  const [version, setVersion] = useState(0); // bump to load from the start again

  useEffect(() => {
    let stop = false; // a late answer for a tab already left is ignored
    listHistory(tab, 0).then((res) => {
      if (stop) return;
      if (res.error) { setError(res.error); return; }
      const got = res.body[tab];
      setError(null);
      setPage({ items: got.items, total: got.total, next: nextOffset(got) });
    });
    return () => { stop = true; };
  }, [tab, version]);

  async function more() {
    const res = await listHistory(tab, page.next);
    if (res.error) { setError(res.error); return; }
    const got = res.body[tab];
    setPage({ items: [...page.items, ...got.items], total: got.total, next: nextOffset(got) });
  }

  async function remove(id) {
    const res = tab === 'lectures' ? await deleteLecture(id) : await deleteConversation(id);
    setAsking(null);
    if (res.error) setError(res.error);
    else setVersion((v) => v + 1);
  }

  const rows = (page?.items ?? []).map(tab === 'lectures' ? lectureRow : conversationRow);
  return (
    <>
      <HistoryHeader />
      <div className="lc-body">
        <main className="lc-main">
          <div className="lc-title-row">
            <h1 className="tk-cd lc-h1">History<span className="tk-dot">.</span></h1>
          </div>
          <p className="tk-mono lc-note hs-privacy">{PRIVACY_NOTE}</p>
          <div className="tk-seg hs-tabs" role="tablist" aria-label="History">
            {TABS.map((t) => (
              <button key={t.id} type="button" role="tab" className="tk-mono tk-seg-btn"
                aria-selected={tab === t.id} aria-pressed={tab === t.id} onClick={() => onTab(t.id)}>{t.label}</button>
            ))}
          </div>
          {error && <p className="lc-alert" role="alert">{error}</p>}
          {page && rows.length === 0 && (
            <p className="tk-mono lc-lede">{tab === 'lectures' ? 'No lectures yet.' : 'No saved conversations yet.'}</p>
          )}
          <ul className="hs-rows" role="tabpanel" aria-label={TABS.find((t) => t.id === tab).label}>
            {rows.map((r) => {
              const name = r.title ?? `the conversation of ${r.when}`;
              const open = () => (tab === 'lectures' ? onOpenLecture(r.id) : onOpenConversation(r.id));
              return (
                <li key={r.id} className="lc-item hs-row">
                  <button type="button" className="hs-open" onClick={open} aria-label={`Open ${name}`}>
                    <span className="tk-mono lc-meta">{r.when}</span>
                    {tab === 'lectures' ? (
                      <>
                        <span className="hs-line">{r.title}</span>
                        <span className="tk-mono lc-meta">{r.subject} · <span className={`lc-chip lc-chip-${r.status}`}>{r.statusLabel}</span></span>
                      </>
                    ) : (
                      <>
                        <span className="hs-line">“{r.firstLine}”</span>
                        <span className="tk-mono lc-meta">{r.persona} · {r.mode} · {r.turns}</span>
                      </>
                    )}
                  </button>
                  <DeleteButtons name={name} asking={asking === r.id} onAsk={() => setAsking(r.id)}
                    onKeep={() => setAsking(null)} onDelete={() => remove(r.id)} />
                </li>
              );
            })}
          </ul>
          {page?.next != null && (
            <button type="button" className="tk-mono tk-ghost lc-btn hs-more" onClick={more}>
              Show more ({page.total - page.items.length} left)
            </button>
          )}
        </main>
      </div>
    </>
  );
}
