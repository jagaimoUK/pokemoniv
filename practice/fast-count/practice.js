"use strict";

const el = (id) => document.getElementById(id);
const [move, speed, sound, signal, status, start, form, answer, result, score] =
  ["move", "speed", "sound", "signal", "status", "start", "answer-form", "answer", "result", "score"].map(el);

const READY_MS = 900;
const PULSE_MS = 185;
const MAX_LATE_MS = 150;
let total = 0, hits = 0, answered = 0, correct = 0;
let phase = "loading", playTimer, cueTimer, cueAnimation, audio;

function setPhase(next) {
  phase = next;
  const running = next === "playing" || next === "answer";
  move.disabled = running || next === "loading" || next === "error";
  speed.disabled = running;
  sound.disabled = running;
  start.disabled = running || next === "loading" || next === "error";
  start.hidden = next === "answer";
  form.hidden = next !== "answer";
}
function pulse() {
  signal.toggleAttribute("data-active", true);
  cueTimer = setTimeout(() => signal.removeAttribute("data-active"), PULSE_MS);
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches && signal.animate) {
    cueAnimation?.cancel();
    cueAnimation = signal.animate([{ transform: "scale(.87)" }, { transform: "scale(1)" }], PULSE_MS);
  }
  if (sound.checked && audio?.state === "running") {
    const now = audio.currentTime;
    const tone = audio.createOscillator();
    const volume = audio.createGain();
    tone.frequency.value = 690;
    volume.gain.setValueAtTime(.07, now);
    volume.gain.exponentialRampToValueAtTime(.001, now + .065);
    tone.connect(volume).connect(audio.destination);
    tone.start(now);
    tone.stop(now + .07);
    tone.onended = () => { tone.disconnect(); volume.disconnect(); };
  }
}
function prepareAudio() {
  if (!sound.checked) return;
  try {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) throw Error("unsupported");
    audio ??= new Audio();
    if (audio.state !== "running") {
      void audio.resume().catch(() => { sound.checked = false; });
    }
  } catch {
    sound.checked = false;
  }
}
function cancelRound(message) {
  clearTimeout(playTimer);
  clearTimeout(cueTimer);
  cueAnimation?.cancel();
  signal.removeAttribute("data-active");
  setPhase("ready");
  status.textContent = message;
}
function tick(deadline, interval) {
  if (phase !== "playing") return;
  if (document.hidden || performance.now() - deadline > MAX_LATE_MS) {
    cancelRound("再生が中断されました。もう一度始めてください。");
    return;
  }
  if (hits === total) {
    setPhase("answer");
    status.textContent = "終了。数えた回数を入力してください。";
    return;
  }
  if (hits === 0) status.textContent = "回数を数えてください。";
  pulse();
  hits++;
  // Never replay multiple cues to catch up after an interrupted or throttled tab.
  const next = performance.now() + interval;
  playTimer = setTimeout(() => tick(next, interval), interval);
}
start.addEventListener("click", () => {
  if (phase !== "ready") return;
  prepareAudio();
  const interval = Number(speed.value);
  total = 3 + Math.floor(Math.random() * 10);
  hits = 0;
  answer.value = "";
  answer.removeAttribute("aria-invalid");
  result.textContent = "";
  status.textContent = move.selectedOptions[0].text + "：画面を見て準備してください。";
  setPhase("playing");
  const deadline = performance.now() + READY_MS;
  playTimer = setTimeout(() => tick(deadline, interval), READY_MS);
});
document.addEventListener("visibilitychange", () => {
  if (phase === "playing" && document.hidden) {
    cancelRound("画面が切り替わったため中断しました。もう一度始めてください。");
  }
});
form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (phase !== "answer") return;
  const value = answer.valueAsNumber;
  if (!Number.isInteger(value) || value < 0 || value > 30) {
    answer.setAttribute("aria-invalid", "true");
    result.textContent = "0〜30の整数を入力してください。";
    answer.focus();
    return;
  }
  answer.removeAttribute("aria-invalid");
  const error = value - total;
  answered++;
  if (!error) correct++;
  result.textContent = error
    ? "正解は" + total + "回。あなたの回答は" + value + "回（" + (error > 0 ? "+" : "−") + Math.abs(error) + "回）。"
    : "正解：" + total + "回。";
  score.textContent = "このセッション：" + correct + " / " + answered + "問正解（" + Math.round(correct * 100 / answered) + "%）";
  setPhase("ready");
  status.textContent = "次の練習にも進めます。";
  start.textContent = "次の練習";
  start.focus();
});

async function loadMoves() {
  try {
    const response = await fetch("../../data/flashcard_catalog.json");
    if (!response.ok) throw Error("catalog unavailable");
    const { moves } = await response.json();
    const oneTurn = Object.entries(moves).filter(([, entry]) =>
      entry.turns === 1 && entry.cost === 0 && entry.gain > 0 && typeof (entry.ja || entry.name) === "string"
    ).sort(([, a], [, b]) => (a.ja || a.name).localeCompare(b.ja || b.name, "ja"));
    if (!oneTurn.length) throw Error("empty move catalog");
    move.replaceChildren(...oneTurn.map(([id, entry]) => new Option(entry.ja || entry.name, id)));
    status.textContent = "準備OK。「練習を始める」を押してください。";
    setPhase("ready");
  } catch {
    move.replaceChildren(new Option("通常技データを取得できません"));
    status.textContent = "通常技データを読み込めませんでした。リポジトリのルートからHTTPで開き直してください。";
    setPhase("error");
  }
}
void loadMoves();
