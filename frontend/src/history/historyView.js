/**
 * historyView.js -- the history API's answers turned into what HistoryPage.jsx
 * draws. Pure: no React, so a node script tests it (history.test.js).
 *
 *   conversationRow  one list row: when, persona, mode, how many turns, and
 *                    the first thing the user said
 *   lectureRow       one list row: when, title, subject, status
 *   chatOf           one conversation as a chat: "You" and "Vaani" bubbles in
 *                    order; a turn with no words on one side has no bubble
 *                    there, and a reply cut by a barge-in says so
 *   nextOffset       where the next page starts, or null after the last one
 */

import { TEXT } from '../lecture/lectureContent.js';
import { formatWhen } from '../lecture/timeFormat.js';

export const TABS = [
  { id: 'conversations', label: 'Conversations' },
  { id: 'lectures', label: 'Lectures' },
];

export const PRIVACY_NOTE =
  'Your conversations are saved to your account so you can read them again. You can delete any of them.';

const MODE = { vad: 'Hands-free', ptt: 'Push to talk' };

export function conversationRow(c) {
  return {
    id: c.id,
    when: formatWhen(c.started_at), // ISO with Z: shown in the browser's own time
    persona: c.persona,
    mode: MODE[c.mode] ?? c.mode,
    turns: `${c.turn_count} ${c.turn_count === 1 ? 'turn' : 'turns'}`,
    firstLine: c.first_line,
  };
}

export function lectureRow(l) {
  return {
    id: l.id,
    when: formatWhen(l.scheduled_start),
    title: l.title,
    subject: l.subject,
    status: l.status,
    statusLabel: TEXT.chip[l.status] ?? l.status,
  };
}

/** Bubbles in order. `note` under a bubble: typed input, or a cut reply. */
export function chatOf(conversation) {
  const out = [];
  for (const t of conversation.turns) {
    if (t.user_text) {
      out.push({ key: `${t.turn_index}-u`, who: 'you', text: t.user_text, note: t.input === 'text' ? 'Typed' : null });
    }
    if (t.reply) {
      out.push({ key: `${t.turn_index}-v`, who: 'vaani', text: t.reply, note: t.outcome === 'cut' ? 'Cut off when you spoke' : null });
    }
  }
  return out;
}

/** The offset of the next page, or null when this page reached the end. */
export function nextOffset(page) {
  const next = page.offset + page.items.length;
  return next < page.total ? next : null;
}
