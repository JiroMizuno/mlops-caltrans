// Level 3 · Aware
// Connects the parts: video from Caltrans, boxes from our worker, drawing on every frame.
import { TEXT, preferredLanguage, saveLanguage } from "./i18n.js";
import { Overlay } from "./overlay.js";
import { Timeline } from "./sync.js";

const RECONNECT_MS = 3000;
const RESTART_PLAYER_MS = 10000;
const READOUT_EVERY_MS = 500;

// DECISION: retry every failed request, 403 included, quickly and often. Caltrans' servers can
// refuse four of five connections, and hls.js by default gives up on the first 403.
const RETRY = {
  maxNumRetry: 30,
  retryDelayMs: 500,
  maxRetryDelayMs: 1000,
  shouldRetry: (config, count) => count < config.maxNumRetry,
};
const LOAD_POLICY = {
  default: { maxTimeToFirstByteMs: 10000, maxLoadTimeMs: 30000, timeoutRetry: RETRY, errorRetry: RETRY },
};

const byId = (id) => document.getElementById(id);
const video = byId("video");
const languageButtons = document.querySelectorAll("[data-language]");
const timeline = new Timeline();
const overlay = new Overlay(byId("overlay"));
let language = preferredLanguage();

function playVideo(url) {
  const hls = new Hls({
    manifestLoadPolicy: LOAD_POLICY,
    playlistLoadPolicy: LOAD_POLICY,
    fragLoadPolicy: LOAD_POLICY,
    // DECISION: play three segments behind the live end. The worker needs one segment's time
    // to work through a segment, so its boxes arrive before the frames they belong to.
    liveSyncDurationCount: 3,
    liveMaxLatencyDurationCount: 7, // further behind than this: jump forward again
    backBufferLength: 30,
  });
  hls.on(Hls.Events.FRAG_BUFFERED, (_, { frag }) => {
    if (typeof frag.sn === "number") timeline.addSegment(frag.sn, frag.start);
  });
  hls.on(Hls.Events.ERROR, (_, { fatal, type }) => {
    if (!fatal) return;
    if (type === Hls.ErrorTypes.MEDIA_ERROR) return hls.recoverMediaError();
    say("cameraDown");
    hls.destroy();
    timeline.clearSegments();
    setTimeout(playVideo, RESTART_PLAYER_MS, url);
  });
  hls.loadSource(url);
  hls.attachMedia(video);
}

function receiveBoxes(address, camId) {
  const url = new URL(address, location.href);
  url.protocol = url.protocol.replace("http", "ws");
  const socket = new WebSocket(url);
  socket.onopen = () => timeline.clearMessages();
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.cam === camId) timeline.addMessage(message);
  };
  socket.onclose = () => setTimeout(receiveBoxes, RECONNECT_MS, address, camId);
}

/** Runs once for every video frame the browser shows. */
function drawFrame(_, { mediaTime }) {
  const moment = timeline.at(mediaTime);
  overlay.draw(moment?.tracks ?? [], mediaTime, TEXT[language].vehicles);
  updateReadout(moment);
  video.requestVideoFrameCallback(drawFrame);
}

let lastReadout = 0;
function updateReadout(moment) {
  if (performance.now() - lastReadout < READOUT_EVERY_MS) return;
  lastReadout = performance.now();
  say(moment ? "" : "waitingForBoxes");
  byId("count").textContent = moment?.tracks.length ?? 0;
  if (moment?.gap) byId("rate").textContent = (1 / moment.gap).toFixed(1);
  if (moment) showValue(byId("model"), moment.message.model);
}

/** Show a message over the video, by its key in i18n.js. An empty key hides it. */
function say(key) {
  const notice = byId("notice");
  if (key === (notice.dataset.text ?? "")) return;
  if (key) showText(notice, key);
  else showValue(notice, "");
}

/** Text from i18n.js. The key stays on the element, so a switch can translate it again. */
function showText(element, key) {
  element.dataset.text = key;
  element.textContent = TEXT[language][key];
}

/** A value that is the same in every language, such as a camera's name. */
function showValue(element, value) {
  delete element.dataset.text;
  element.textContent = value;
}

/** Runs once at the start, and again when somebody presses EN or JP. */
function showLanguage(code) {
  language = code;
  document.documentElement.lang = code; // also tells the browser which Japanese font to use
  document.title = TEXT[code].pageTitle;
  video.setAttribute("aria-label", TEXT[code].videoLabel);
  for (const element of document.querySelectorAll("[data-text]")) showText(element, element.dataset.text);
  for (const button of languageButtons) button.setAttribute("aria-pressed", button.dataset.language === code);
  showLocalTime();
}

function showLocalTime() {
  const { timeLocale, localTime } = TEXT[language];
  const format = { hour: "numeric", minute: "2-digit", timeZone: "America/Los_Angeles" };
  byId("local-time").textContent = localTime(new Date().toLocaleTimeString(timeLocale, format));
}

async function main() {
  showLanguage(language);
  for (const button of languageButtons) {
    button.addEventListener("click", () => {
      showLanguage(button.dataset.language);
      saveLanguage(button.dataset.language);
    });
  }
  setInterval(showLocalTime, 10000);
  const camera = await (await fetch("/api/camera")).json();
  showValue(byId("camera-name"), camera.name);
  if (!globalThis.Hls?.isSupported() || !video.requestVideoFrameCallback) {
    return say("unsupported");
  }
  playVideo(camera.stream);
  receiveBoxes(camera.ws, camera.id);
  video.requestVideoFrameCallback(drawFrame);
}

main();
