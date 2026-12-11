/**
 * micGraph.js -- open and close the microphone's audio graph: the browser's
 * mic stream, a 16 kHz AudioContext, and the AudioWorklet that cuts the
 * audio into 640-byte frames (public/audio-processor.js).
 *
 * Moved out of useAudioCapture.js (steps A to D, and teardown steps 2 to 4,
 * unchanged) because the mic is no longer tied to the session: a typed
 * message sent with no session open opens one with no mic at all
 * (StudioPage.jsx openTextSession).
 *
 * The graph: mic -> worklet -> a gain of 0 -> speakers. The worklet must be
 * connected to the output or the browser never runs it; the zero gain keeps
 * the user from hearing themselves.
 */

import { AUDIO_SAMPLE_RATE } from '../config.js';

/** Why this browser cannot capture the mic, or null if it can. */
export function micSupportError() {
  // One plain sentence for both missing pieces (getUserMedia, AudioContext):
  // the user can only change browser, whichever one is missing.
  const unsupported = "This browser can't record from the microphone. Try a recent Chrome, Edge or Firefox.";
  if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') return unsupported;
  if (!(window.AudioContext || window.webkitAudioContext)) return unsupported;
  return null;
}

/**
 * Ask for the mic and build the graph. Throws what getUserMedia throws
 * (NotAllowedError when the user refuses); a half-built graph is closed
 * before the error leaves, so nothing keeps the mic light on.
 *
 * @returns {Promise<{ stream: MediaStream, audioCtx: AudioContext, workletNode: AudioWorkletNode, muteNode: GainNode }>}
 */
export async function openMicGraph() {
  const graph = { stream: null, audioCtx: null, workletNode: null, muteNode: null };
  try {
    // Step A: Request microphone access
    graph.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        sampleRate: AUDIO_SAMPLE_RATE,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
      video: false,
    });

    // Step B: Initialize AudioContext at target sample rate (16 kHz)
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    graph.audioCtx = new AudioContextClass({ sampleRate: AUDIO_SAMPLE_RATE, latencyHint: 'interactive' });
    if (graph.audioCtx.state === 'suspended') {
      await graph.audioCtx.resume();
    }

    // Step C: Load AudioWorklet module
    await graph.audioCtx.audioWorklet.addModule('/audio-processor.js');

    // Step D: Build Web Audio processing graph
    const sourceNode = graph.audioCtx.createMediaStreamSource(graph.stream);
    graph.workletNode = new AudioWorkletNode(graph.audioCtx, 'vaani-audio-processor');
    graph.muteNode = graph.audioCtx.createGain();
    graph.muteNode.gain.value = 0;
    sourceNode.connect(graph.workletNode);
    graph.workletNode.connect(graph.muteNode);
    graph.muteNode.connect(graph.audioCtx.destination);
    return graph;
  } catch (err) {
    closeMicGraph(graph);
    throw err;
  }
}

/** Stop the mic and take the graph apart. Safe on a half-built graph or null. */
export function closeMicGraph(graph) {
  if (!graph) return;
  // Stopping every track is what turns the browser's mic indicator off.
  if (graph.stream) graph.stream.getTracks().forEach((track) => track.stop());
  if (graph.workletNode) {
    graph.workletNode.port.onmessage = null; // no frame reaches the socket after this
    graph.workletNode.disconnect();
  }
  if (graph.muteNode) graph.muteNode.disconnect();
  if (graph.audioCtx && graph.audioCtx.state !== 'closed') {
    graph.audioCtx.close().catch(() => {});
  }
}
