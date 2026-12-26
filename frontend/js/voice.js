// Voice: records a short clip, asks the server to write it down, and plays Genie's reply.
import { ApiError, explain } from "./api.js";

const RATE = 16000;
const LONGEST = 15; // seconds. The server refuses more

export const canRecord = () => Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && window.OfflineAudioContext);

let speaker; // one for the page. Phones only let it play if a tap started it, so the microphone button does
let playing;

export function wake() {
  speaker ||= new AudioContext();
  speaker.resume().catch(() => {});
}

export function hush() {
  playing?.stop();
  playing = null;
  window.speechSynthesis?.cancel();
}

async function post(path, body) {
  let response;
  try {
    response = await fetch("/api/voice/" + path, { method: "POST", body, headers: body ? { "Content-Type": "audio/wav" } : {}, signal: AbortSignal.timeout(25000) });
  } catch {
    throw new ApiError(0, "OFFLINE", "Twiggy could not be reached. You can still type.");
  }
  if (!response.ok) throw new ApiError(response.status, null, explain(await response.json().catch(() => null), response.status));
  return response;
}

/** Plain sound, one channel. The server can then see exactly how long it is before it pays for it. */
function wav(samples) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const word = (at, text) => [...text].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); word(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  word(36, "data"); view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 32767, true));
  return view.buffer;
}

/** Starts recording. `stop()` ends it, and `sound` then gives the clip. `cancel()` throws it away. */
export async function record(onEnd) {
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (error) {
    throw new Error(error.name === "NotFoundError" ? "No microphone was found. You can still type." : "Twiggy may not use your microphone. Allow it in your browser, or type instead.");
  }
  const recorder = new MediaRecorder(stream);
  const parts = [];
  let dropped = false;
  recorder.ondataavailable = (e) => parts.push(e.data);
  const ended = new Promise((resolve) => (recorder.onstop = resolve));
  const stop = () => recorder.state !== "inactive" && recorder.stop();
  const timer = setTimeout(stop, LONGEST * 1000);
  ended.then(() => {
    clearTimeout(timer);
    stream.getTracks().forEach((track) => track.stop()); // the browser's recording light goes off
    if (!dropped) onEnd();
  });
  recorder.start();
  return {
    stop,
    cancel() { dropped = true; stop(); },
    async sound() {
      await ended;
      const raw = await new Blob(parts).arrayBuffer();
      const heard = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(raw); // also brings it to our rate
      return wav(heard.getChannelData(0).subarray(0, LONGEST * RATE));
    },
  };
}

export async function writeDown(clip) {
  const response = await post("listen", clip);
  return (await response.json()).text;
}

/** Reads out Genie's newest reply. When the good voice is not available, the browser's own voice does it. */
export async function sayReply(text, wanted) {
  hush();
  try {
    const sound = await speaker.decodeAudioData(await (await post("speak")).arrayBuffer());
    if (!wanted()) return;
    playing = speaker.createBufferSource();
    playing.buffer = sound;
    playing.connect(speaker.destination);
    playing.start();
  } catch {
    if (!wanted() || !window.speechSynthesis) return;
    const line = new SpeechSynthesisUtterance(text.replace(/[*_#]/g, ""));
    line.lang = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN";
    speechSynthesis.speak(line);
  }
}
