/**
 * ConversationView -- one saved conversation as a chat transcript: what you
 * said (or typed) on the right, Vaani's whole reply on the left, in order
 * (historyView.js chatOf). A reply cut short by a barge-in says so. Delete
 * asks first, then goes back to the list.
 */

import { useEffect, useState } from 'react';
import { deleteConversation, getConversation } from './historyApi.js';
import HistoryHeader from './HistoryHeader.jsx';
import { chatOf, conversationRow } from './historyView.js';

export default function ConversationView({ id, onBack }) {
  const [conversation, setConversation] = useState(null);
  const [error, setError] = useState(null);
  const [asking, setAsking] = useState(false);

  useEffect(() => {
    let stop = false;
    getConversation(id).then((res) => {
      if (stop) return;
      if (res.error) setError(res.error);
      else setConversation(res.body);
    });
    return () => { stop = true; };
  }, [id]);

  async function remove() {
    const res = await deleteConversation(id);
    if (res.error) { setError(res.error); setAsking(false); }
    else onBack();
  }

  const head = conversation && conversationRow({ ...conversation, turn_count: conversation.turns.length, first_line: '' });
  return (
    <>
      <HistoryHeader />
      <div className="lc-body">
        <main className="lc-main">
          <button type="button" className="tk-mono lc-text-btn" onClick={onBack}>← Back to history</button>
          {error && <p className="lc-alert" role="alert">{error}</p>}
          {!conversation && !error && <p className="tk-mono lc-lede">Loading…</p>}
          {conversation && (
            <>
              <div className="hs-chat-head">
                <span className="tk-mono lc-meta">{head.when} · {head.persona} · {head.mode}</span>
                {asking ? (
                  <div role="alertdialog" aria-label="Delete this conversation?" className="tk-mono lc-confirm">
                    <span>Delete it? It cannot be brought back.</span>
                    <button type="button" className="tk-mono tk-pill lc-pill-sm" autoFocus onClick={() => setAsking(false)}>Keep</button>
                    <button type="button" className="tk-mono lc-pill-sm lc-pill-ink" onClick={remove}>Delete</button>
                  </div>
                ) : (
                  <button type="button" className="tk-mono lc-text-btn" onClick={() => setAsking(true)}>Delete conversation</button>
                )}
              </div>
              <ol className="hs-chat" aria-label="Conversation">
                {chatOf(conversation).map((b) => (
                  <li key={b.key} className={`hs-bubble hs-${b.who}`}>
                    <span className="tk-mono lc-label">{b.who === 'you' ? 'You' : 'Vaani'}</span>
                    <p>{b.text}</p>
                    {b.note && <span className="tk-mono lc-meta">{b.note}</span>}
                  </li>
                ))}
              </ol>
            </>
          )}
        </main>
      </div>
    </>
  );
}
