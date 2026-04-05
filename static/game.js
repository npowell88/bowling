// Bowling scoreboard front-end.
// Polls /api/game on load, lets user start a new game, and drives the
// Pins-Ready / Capture-Throw workflow.

const $ = (id) => document.getElementById(id);
const setupSec = $("setup");
const gameSec = $("game");
const playerInputs = $("player-inputs");
const scoreboard = $("scoreboard");
const currentTurn = $("current-turn");
const pinIconRow = $("pin-icon-row");
const message = $("message");
const verifyBtn = $("verify-btn");
const throwBtn = $("throw-btn");
const visionLog = $("vision-log");
const fallbackBanner = $("fallback-banner");
const previewBtn = $("preview-btn");
const lastFrameImg = $("last-frame");
const noFrameMsg = $("no-frame-msg");
const celebration = $("celebration");
const celebrationText = $("celebration-text");
const busy = $("busy");

let state = null;
let actionInFlight = false;

function refreshFrameImage(ts) {
  // Cache-buster so the browser actually fetches the new frame.
  lastFrameImg.src = `/api/last_frame.jpg?ts=${ts || Date.now()}`;
  lastFrameImg.classList.remove("hidden");
  noFrameMsg.classList.add("hidden");
}

function updateFallbackBanner(d) {
  if (d.used_fallback) {
    const models = (d.models_used || []).join(", ");
    fallbackBanner.innerHTML =
      "⚠️ Gemini Pro was unavailable — used Flash model" +
      (models ? ` (${escapeHtml(models)})` : "") +
      " for this count. Results may be less accurate.";
    fallbackBanner.classList.remove("hidden");
  } else {
    fallbackBanner.classList.add("hidden");
  }
}

// ---------------- setup screen ----------------

function addPlayerInput(value = "") {
  const row = document.createElement("div");
  row.className = "player-row";
  const input = document.createElement("input");
  input.type = "text";
  input.placeholder = "Player name";
  input.maxLength = 20;
  input.value = value;
  row.appendChild(input);
  if (playerInputs.children.length > 0) {
    const rm = document.createElement("button");
    rm.textContent = "×";
    rm.type = "button";
    rm.onclick = () => row.remove();
    row.appendChild(rm);
  }
  playerInputs.appendChild(row);
}

$("add-player-btn").onclick = () => {
  if (playerInputs.children.length < 6) addPlayerInput();
};

$("start-game-btn").onclick = async () => {
  const names = [...playerInputs.querySelectorAll("input")]
    .map((i) => i.value.trim())
    .filter(Boolean);
  if (names.length === 0) {
    showMessage("Enter at least one player name.", "error");
    return;
  }
  const r = await fetch("/api/game", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ players: names }),
  });
  const d = await r.json();
  if (!r.ok) {
    showMessage(d.error || "failed to start game", "error");
    return;
  }
  applyGameState(d);
};

$("new-game-btn").onclick = async () => {
  if (!confirm("End the current game and start over?")) return;
  await fetch("/api/game", { method: "DELETE" });
  state = null;
  render();
};

// ---------------- actions ----------------

verifyBtn.onclick = async () => {
  if (actionInFlight) return;
  actionInFlight = true;
  showBusy("Checking pin setup…");
  try {
    const r = await fetch("/api/verify_setup", { method: "POST" });
    const d = await r.json();
    if (!r.ok) {
      showMessage(d.error || "verify failed", "error");
      return;
    }
    visionLog.textContent = `votes: [${d.votes.join(", ")}] → ${d.standing} standing`;
    refreshFrameImage(d.frame_ts);
    updateFallbackBanner(d);
    if (d.verified) {
      showMessage("All 10 pins up. Roll the ball!", "success");
    } else {
      showMessage(
        `Only ${d.standing} pins standing — please set up all 10 and try again.`,
        "error",
      );
    }
    applyGameState({ state: "active", game: d.game });
  } finally {
    hideBusy();
    actionInFlight = false;
  }
};

throwBtn.onclick = async () => {
  if (actionInFlight) return;
  actionInFlight = true;
  showBusy("Counting pins after throw…");
  try {
    const r = await fetch("/api/throw", { method: "POST" });
    const d = await r.json();
    if (!r.ok) {
      showMessage(d.error || "throw failed", "error");
      return;
    }
    visionLog.textContent = `votes: [${d.votes.join(", ")}] → ${d.event.standing} standing, ${d.event.knocked} knocked down`;
    refreshFrameImage(d.frame_ts);
    updateFallbackBanner(d);
    applyGameState({ state: "active", game: d.game });
    if (d.event.strike) showCelebration("STRIKE!", "strike");
    else if (d.event.spare) showCelebration("SPARE!", "spare");
    else if (d.event.game_over) showCelebration("GAME OVER", "strike");
    else showMessage(`${d.event.knocked} pins down, ${d.event.standing} left.`, "success");
  } finally {
    hideBusy();
    actionInFlight = false;
  }
};

previewBtn.onclick = async () => {
  if (actionInFlight) return;
  actionInFlight = true;
  showBusy("Capturing preview…");
  try {
    const r = await fetch("/api/preview", { method: "POST" });
    const d = await r.json();
    if (!r.ok) {
      showMessage(d.error || "preview failed", "error");
      return;
    }
    refreshFrameImage(d.ts);
    showMessage("Preview captured. Reposition the camera if needed.", "success");
  } finally {
    hideBusy();
    actionInFlight = false;
  }
};

// keyboard shortcuts
document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;
  if (state === null || !state.game) return;
  const phase = state.game.phase;
  if ((e.key === " " || e.code === "Space") && phase === "throwing") {
    e.preventDefault();
    throwBtn.click();
  } else if ((e.key === "v" || e.key === "V") && phase === "setup_pins") {
    e.preventDefault();
    verifyBtn.click();
  } else if (e.key === "p" || e.key === "P") {
    e.preventDefault();
    previewBtn.click();
  }
});

// ---------------- rendering ----------------

function applyGameState(data) {
  state = data;
  render();
}

function render() {
  if (state === null || state.state !== "active") {
    setupSec.classList.remove("hidden");
    gameSec.classList.add("hidden");
    if (playerInputs.children.length === 0) {
      addPlayerInput();
      addPlayerInput();
    }
    return;
  }
  setupSec.classList.add("hidden");
  gameSec.classList.remove("hidden");
  renderScoreboard(state.game);
  renderStatus(state.game);
}

function throwSymbol(throws, idx, frameIdx) {
  const t = throws[idx];
  if (t === undefined) return "";
  // Strike
  if (frameIdx < 9 && idx === 0 && t === 10) return "X";
  if (frameIdx === 9 && t === 10) {
    // In 10th frame: strike symbol any time a throw knocks all 10
    // but only when the lane was full (idx 0, or after previous strike/spare)
    const prev = throws.slice(0, idx);
    const laneFull =
      idx === 0 ||
      (idx === 1 && prev[0] === 10) ||
      (idx === 2 && (prev[1] === 10 || prev[0] + prev[1] === 10));
    if (laneFull) return "X";
  }
  // Spare
  if (idx > 0 && throws[idx - 1] !== 10 && throws[idx - 1] + t === 10) return "/";
  if (frameIdx === 9 && idx === 2 && throws[0] === 10 && throws[1] !== 10 && throws[1] + t === 10) return "/";
  if (t === 0) return "–";
  return String(t);
}

function renderScoreboard(game) {
  const rows = [];
  // header
  let header = "<tr><th></th>";
  for (let i = 1; i <= 10; i++) header += `<th>${i}</th>`;
  header += "<th>Total</th></tr>";
  rows.push(header);
  game.players.forEach((p, pi) => {
    const isCurrent = pi === game.current_player_idx && game.phase !== "done";
    let row = `<tr class="${isCurrent ? "current-player" : ""}"><td class="name">${escapeHtml(p.name)}</td>`;
    for (let fi = 0; fi < 10; fi++) {
      const throws = p.frames[fi];
      const running = p.scores[fi];
      const frameCurrent = isCurrent && fi === game.current_frame_idx;
      const throwsHtml = throws
        .map((_, ti) => `<span>${throwSymbol(throws, ti, fi)}</span>`)
        .join("");
      row += `<td class="frame ${fi === 9 ? "tenth" : ""} ${frameCurrent ? "current" : ""}">
        <div class="frame-cell">
          <div class="throws">${throwsHtml}</div>
          <div class="running">${running ?? ""}</div>
        </div>
      </td>`;
    }
    row += `<td class="total">${p.total}</td></tr>`;
    rows.push(row);
  });
  scoreboard.innerHTML = `<table class="board">${rows.join("")}</table>`;
}

function renderStatus(game) {
  const p = game.players[game.current_player_idx];
  if (game.phase === "done") {
    const winner = [...game.players].sort((a, b) => b.total - a.total)[0];
    currentTurn.innerHTML = `🏆 <span class="highlight">${escapeHtml(winner.name)}</span> wins with ${winner.total}!`;
    pinIconRow.textContent = "";
    verifyBtn.classList.add("hidden");
    throwBtn.classList.add("hidden");
    return;
  }
  currentTurn.innerHTML = `Frame ${game.current_frame_idx + 1} — <span class="highlight">${escapeHtml(p.name)}</span>`;
  // Pin icon row: shows which pins are currently up (🟢) vs knocked (⚫)
  const standing = game.pins_standing;
  pinIconRow.textContent = "🟢".repeat(standing) + "⚫".repeat(10 - standing);
  if (game.phase === "setup_pins") {
    verifyBtn.classList.remove("hidden");
    throwBtn.classList.add("hidden");
    if (!message.textContent) {
      showMessage("Set up all 10 pins, then press 'Pins Ready'.", null);
    }
  } else if (game.phase === "throwing") {
    verifyBtn.classList.add("hidden");
    throwBtn.classList.remove("hidden");
  }
}

// ---------------- UI helpers ----------------

function showMessage(text, kind) {
  message.textContent = text;
  message.className = kind || "";
}
function showBusy(text) {
  $("busy-msg").textContent = text;
  busy.classList.remove("hidden");
}
function hideBusy() {
  busy.classList.add("hidden");
}
function showCelebration(text, cls) {
  celebrationText.textContent = text;
  celebration.className = cls;
  celebration.classList.remove("hidden");
  setTimeout(() => celebration.classList.add("hidden"), 1800);
}
function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]),
  );
}

// ---------------- bootstrap ----------------

(async function init() {
  const r = await fetch("/api/game");
  const d = await r.json();
  applyGameState(d);
  // If a frame was captured before a page reload, show it.
  try {
    const head = await fetch("/api/last_frame.jpg", { method: "HEAD" });
    if (head.ok) refreshFrameImage();
  } catch (_) { /* ignore */ }
})();
