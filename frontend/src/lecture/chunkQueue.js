/**
 * chunkQueue.js -- the in-memory retry queue for recorded chunks.
 *
 * Recording sends one complete audio file every 30 s (POST .../chunks).
 * A post can fail (Wi-Fi blip). The chunk must not be lost, so it waits in
 * this queue and is sent again on the next drain(). Memory only: closing the
 * tab loses what is still waiting, which is why the page warns before closing.
 *
 * Why resending is safe: the server ignores a seq it already has and answers
 * duplicate:true, so a post whose answer was lost can be repeated.
 *
 * `send(item)` is given by the caller and returns { ok, retry }:
 *   ok     the server took the chunk;
 *   retry  false when the server REFUSED it (409/413/422): sending the same
 *          bytes again cannot work, so the chunk is dropped and counted failed.
 * item = { seq, offsetMs, blob }.
 *
 * stats().states lists every chunk by seq: "sent", "waiting" or "failed".
 * The recording screen draws one lamp per chunk from it.
 *
 * Plain JS, no React: tested by node (chunkQueue.test.js).
 */

export function createChunkQueue({ send }) {
  const waiting = []; // chunks not yet taken by the server, in seq order
  let sent = 0;
  let failed = 0;
  let total = 0;
  let draining = false;
  const states = []; // states[seq] = 'sent' | 'waiting' | 'failed'

  function add(item) {
    waiting.push(item);
    total += 1;
    states[item.seq] = 'waiting';
  }

  /** One pass over everything waiting. A chunk that fails stays for the next
   *  pass; a refused one is dropped. Two passes at once would send a chunk
   *  twice, so a second call while one runs does nothing. */
  async function drain() {
    if (draining) return;
    draining = true;
    try {
      for (const item of [...waiting]) {
        const result = await send(item);
        if (result.ok) {
          sent += 1;
          states[item.seq] = 'sent';
          waiting.splice(waiting.indexOf(item), 1);
        } else if (result.retry === false) {
          failed += 1;
          states[item.seq] = 'failed';
          waiting.splice(waiting.indexOf(item), 1);
        }
      }
    } finally {
      draining = false;
    }
  }

  /** Drain until nothing waits or `attempts` passes are used up. Used by
   *  "End lecture": every chunk must be on the server before finish. */
  async function drainAll(attempts, pause) {
    for (let i = 0; i < attempts && waiting.length > 0; i += 1) {
      await drain();
      if (waiting.length > 0) await pause();
    }
    return waiting.length === 0;
  }

  const stats = () => ({ total, sent, failed, waiting: waiting.length, states: [...states] });
  return { add, drain, drainAll, stats };
}
