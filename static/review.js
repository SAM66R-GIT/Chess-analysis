/* review.js — chess.com-style game review rendering, nav, keyboard, analysis board */

"use strict";

// ============================== State ==============================
const S = {
  reviewBoard: null,
  abBoard: null,
  data: null,        // { meta, moves, report, positions }
  ply: 0,            // 0 = start position, i = after move i
  flipped: false,
  jobTimer: null,
  currentGameId: null,
  playTimer: null,
  playing: false,
  pvState: null,     // { moves: [{san, uci, fen, turn}], step, cp, mate }
  // analysis board
  abHistory: [],     // FENs
  abMoves: [],       // SANs
  abChess: new Chess(),
  abTimer: null,
};

// ============================== Elements ==============================
const $ = (id) => document.getElementById(id);

// ============================== Tabs ==============================
function switchTab(which) {
  $("tab-review").classList.toggle("active", which === "review");
  $("tab-board").classList.toggle("active", which === "board");
  $("view-review").classList.toggle("hidden", which !== "review");
  $("view-board").classList.toggle("hidden", which !== "board");
  if (which === "review") {
    stopPlay();
    fitBoard();
    scrollMoveIntoView();
  } else {
    if (!S.abBoard) initAnalysisBoard();
    fitAnalysisBoard();
  }
}
$("tab-review").addEventListener("click", () => switchTab("review"));
$("tab-board").addEventListener("click", () => switchTab("board"));

function switchPanelTab(which) {
  const isMoves = which === "moves";
  $("panel-tab-moves").classList.toggle("active", isMoves);
  $("panel-tab-moments").classList.toggle("active", !isMoves);
  $("movelist-wrap").classList.toggle("hidden", !isMoves);
  $("key-moments-wrap").classList.toggle("hidden", isMoves);
  if (isMoves) scrollMoveIntoView();
}
$("panel-tab-moves").addEventListener("click", () => switchPanelTab("moves"));
$("panel-tab-moments").addEventListener("click", () => switchPanelTab("moments"));

// ============================== Import & analyze ==============================
async function importGame() {
  const url = $("game-url").value.trim();
  const errEl = $("import-error");
  errEl.textContent = "";
  if (!url) { errEl.textContent = "Paste a chess.com game link first."; return; }

  const btn = $("btn-import");
  btn.disabled = true;
  btn.textContent = "Importing…";
  try {
    const res = await fetch("/api/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Import failed");

    S.currentGameId = data.game.id;
    if (data.cached) {
      loadReview(data.result);
      return;
    }
    if (data.job) {
      pollProgress(data.job);
      return;
    }
    // Fallback: start analysis separately
    const res2 = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, id: data.game.id }),
    });
    const data2 = await res2.json();
    if (!res2.ok) throw new Error(data2.error || "Could not start analysis");
    if (data2.cached) { loadReview(data2.result); return; }
    pollProgress(data2.job);
  } catch (e) {
    errEl.textContent = e.message;
  } finally {
    btn.disabled = false;
    btn.textContent = "Import & Review";
  }
}
$("btn-import").addEventListener("click", importGame);
$("game-url").addEventListener("keydown", (e) => { if (e.key === "Enter") importGame(); });

function pollProgress(job) {
  $("progress-panel").classList.remove("hidden");
  $("engine-status").textContent = "● analyzing";
  $("engine-status").classList.add("busy");
  $("engine-status").classList.remove("ok");

  clearInterval(S.jobTimer);
  S.jobTimer = setInterval(async () => {
    try {
      const res = await fetch(`/api/analyze/status?job=${job}`);
      const data = await res.json();
      if (data.status === "done") {
        clearInterval(S.jobTimer);
        $("progress-panel").classList.add("hidden");
        $("engine-status").textContent = "● engine ready";
        $("engine-status").classList.add("ok");
        $("engine-status").classList.remove("busy");
        loadReview(data.result);
      } else if (data.status === "error") {
        clearInterval(S.jobTimer);
        $("progress-panel").classList.add("hidden");
        $("engine-status").textContent = "● engine error";
        $("engine-status").classList.remove("busy");
        $("import-error").textContent = "Analysis failed: " + (data.error || "unknown error");
      } else {
        const pct = data.total ? Math.round((data.done / data.total) * 100) : 0;
        $("progress-fill").style.width = pct + "%";
        $("progress-text").textContent =
          `${data.current || "…"} — ${data.done}/${data.total} moves (${pct}%)`;
      }
    } catch (e) { /* transient network error; keep polling */ }
  }, 500);
}

// ============================== Icons ==============================
function iconFor(label) {
  return ICON_PATHS[label] || ICON_PATHS["blunder"];
}

// ============================== Load review ==============================
function loadReview(data) {
  S.data = data;
  S.ply = data.positions.length - 1;  // start at end of game

  $("welcome").classList.add("hidden");
  $("report-header").classList.remove("hidden");
  $("review-grid").classList.remove("hidden");
  switchPanelTab("moves");

  const rep = data.report;
  $("rep-white").textContent = rep.white + (rep.white_rating ? ` (${rep.white_rating})` : "");
  $("rep-black").textContent = rep.black + (rep.black_rating ? ` (${rep.black_rating})` : "");
  $("acc-white").textContent = rep.accuracy_white;
  $("acc-black").textContent = rep.accuracy_black;
  $("rep-opening").textContent = rep.opening;
  $("rep-result").textContent = rep.result;
  $("rep-meta").textContent =
    [rep.date, rep.time_control].filter(Boolean).join(" · ");

  renderCounts("counts-white", rep.counts_white);
  renderCounts("counts-black", rep.counts_black);
  renderMoveList();
  renderKeyMoments(rep.key_moments);
  $("moments-badge").textContent = rep.key_moments.length;
  drawEvalGraph(rep.graph);

  // Board
  if (S.reviewBoard) S.reviewBoard.destroy();
  S.reviewBoard = makeBoard("board", { draggable: false });
  S.reviewBoard.orientation(S.flipped ? "black" : "white");

  // Resize board to fit available height exactly (no page scrolling)
  fitBoard();

  gotoPly(S.ply);
}

function formatClock(clk) {
  if (!clk) return "--:--";
  // e.g. "0:06:28.9" -> "6:28", "1:02:05" -> "1:02:05"
  const clean = String(clk).split(".")[0];
  const parts = clean.split(":");
  if (parts.length === 3 && parts[0] === "0") {
    return `${parseInt(parts[1], 10)}:${parts[2]}`;
  }
  return clean;
}

function updatePlayerBars(ply) {
  if (!S.data) return;
  const rep = S.data.report;
  const moves = S.data.moves || [];
  let wClk = null;
  let bClk = null;
  for (let i = 0; i < Math.min(ply, moves.length); i++) {
    if (moves[i].clock) {
      if (moves[i].color === "w") wClk = moves[i].clock;
      else bClk = moves[i].clock;
    }
  }
  const wLabel = rep.white + (rep.white_rating ? ` (${rep.white_rating})` : "");
  const bLabel = rep.black + (rep.black_rating ? ` (${rep.black_rating})` : "");
  const topIsWhite = S.flipped;
  $("player-top-name").textContent = topIsWhite ? wLabel : bLabel;
  $("player-top-dot").className = "player-dot " + (topIsWhite ? "white" : "black");
  $("player-top-clock").textContent = formatClock(topIsWhite ? wClk : bClk);
  $("player-bottom-name").textContent = topIsWhite ? bLabel : wLabel;
  $("player-bottom-dot").className = "player-dot " + (topIsWhite ? "black" : "white");
  $("player-bottom-clock").textContent = formatClock(topIsWhite ? bClk : wClk);
}

// fit the board + eval bar to fill the available stage height
function fitBoard() {
  const stage = document.getElementById("review-grid");
  if (!stage || stage.classList.contains("hidden")) return;
  const rect = stage.getBoundingClientRect();
  const leftEl = document.getElementById("left-panel");
  const leftW = leftEl ? leftEl.getBoundingClientRect().width : 0;
  const panelEl = stage.querySelector(".panel");
  const panelW = panelEl ? panelEl.getBoundingClientRect().width : 370;
  const availH = rect.height - 84; // top + bottom player bars
  const availW = stage.clientWidth - leftW - panelW - 72;
  const rawSide = Math.max(240, Math.min(availH, availW, 780));
  const side = Math.floor(rawSide / 8) * 8;
  const el = document.getElementById("board");
  el.style.width = side + "px";
  const bar = stage.querySelector(".evalbar");
  if (bar) bar.style.height = side + "px";
  if (S.reviewBoard) S.reviewBoard.resize();
}

function fitAnalysisBoard() {
  const view = document.getElementById("view-board");
  if (!view || view.classList.contains("hidden")) return;
  const stage = view.querySelector(".stage");
  if (!stage) return;
  const rect = stage.getBoundingClientRect();
  const panelEl = stage.querySelector(".panel");
  const panelW = panelEl ? panelEl.getBoundingClientRect().width : 410;
  const availH = rect.height - 64;
  const availW = stage.clientWidth - panelW - 56;
  const rawSide = Math.max(240, Math.min(availH, availW, 820));
  const side = Math.floor(rawSide / 8) * 8;
  const el = document.getElementById("ab-board");
  if (el) el.style.width = side + "px";
  const bar = stage.querySelector(".evalbar");
  if (bar) bar.style.height = side + "px";
  if (S.abBoard) S.abBoard.resize();
}

window.addEventListener("resize", () => {
  if (S.data) drawEvalGraph(S.data.report.graph);
  fitBoard();
  fitAnalysisBoard();
});

function renderCounts(elId, counts) {
  const order = ["blunder", "mistake", "inaccuracy", "great", "brilliant", "missed_win", "book"];
  const names = {
    blunder: "✗", mistake: "△", inaccuracy: "△!", great: "★", brilliant: "★!",
    missed_win: "?!", book: "📖",
  };
  const el = $(elId);
  el.innerHTML = "";
  for (const k of order) {
    if (counts[k]) {
      const span = document.createElement("span");
      span.className = "c " + k;
      span.innerHTML = `<img class="mi" src="${ICON_PATHS[k] || ICON_PATHS.blunder}"> ${counts[k]}`;
      el.appendChild(span);
    }
  }
}

// ============================== Navigation ==============================
function exitPvMode() {
  const wasActive = Boolean(S.pvState);
  S.pvState = null;
  const nav = $("pv-nav");
  if (nav) nav.classList.add("hidden");
  if (wasActive) $("deep-lines").classList.add("hidden");
}

function gotoPly(ply) {
  if (!S.data) return;
  exitPvMode();
  S.ply = Math.max(0, Math.min(S.data.positions.length - 1, ply));
  const fen = S.data.positions[S.ply];
  S.reviewBoard.position(fen);

  const boardEl = document.getElementById("board");
  boardEl.dataset.orientation = S.reviewBoard.orientation();
  clearSymbols(boardEl);
  clearMarks(boardEl);
  clearArrows(boardEl);

  const moveIdx = S.ply - 1;  // index into moves[] (-1 = start)
  highlightMove(moveIdx);
  updatePlayerBars(S.ply);

  if (moveIdx >= 0) {
    const m = S.data.moves[moveIdx];
    showCoach(m);
    setEvalBar("evalbar-white", "evalbar-text", m.eval_after, m.eval_mate);
    const bad = ["blunder", "mistake", "inaccuracy", "missed_win"].includes(m.label);
    if (m.label === "book") {
      markSquares(boardEl, m.uci.slice(0, 2), m.uci.slice(2, 4), false);
      drawArrow(boardEl, m.uci.slice(0, 2), m.uci.slice(2, 4), LABEL_COLORS.book);
    } else if (bad && m.best_uci) {
      markSquares(boardEl, m.uci.slice(0, 2), m.uci.slice(2, 4), true);
      drawArrow(boardEl, m.best_uci.slice(0, 2), m.best_uci.slice(2, 4), LABEL_COLORS.best);
    } else {
      markSquares(boardEl, m.uci.slice(0, 2), m.uci.slice(2, 4), false);
      clearArrows(boardEl);
    }
    // Show the move-quality symbol on top of the piece's destination square.
    if (ICON_PATHS[m.label]) {
      drawMoveSymbol(boardEl, m.uci.slice(2, 4), m.label);
    }
  } else {
    showStartCoach();
    setEvalBar("evalbar-white", "evalbar-text", 20, null);
    clearMarks(boardEl);
    clearArrows(boardEl);
  }

  // deep-lines box starts hidden until opened
  if (moveIdx < 0) $("deep-lines").classList.add("hidden");
}

function showStartCoach() {
  const icon = $("coach-icon");
  icon.hidden = true;
  icon.src = "";
  $("coach-label").textContent = "Start";
  $("coach-label").className = "move-badge";
  $("coach-move").textContent = "Initial position";
  $("coach-eval").hidden = true;
  $("coach-text").classList.add("hidden");
  $("coach-text").textContent = "";
  $("btn-explain").disabled = true;
  $("btn-best").disabled = true;
  $("btn-next-moment").disabled = true;
}

function showCoach(m) {
  const icon = $("coach-icon");
  icon.hidden = false;
  icon.src = iconFor(m.label);
  $("coach-label").textContent = m.label_text;
  $("coach-label").className = "move-badge " + m.label;
  const moveLine = `${m.color === "w" ? "White" : "Black"} ${m.move_no}. ${m.san}` +
    (m.phase ? `  ·  ${m.phase}` : "");
  $("coach-move").textContent = moveLine;
  const ev = m.eval_mate !== null && m.eval_mate !== undefined
    ? (m.eval_mate > 0 ? "M+" + m.eval_mate : "-M" + Math.abs(m.eval_mate))
    : (m.eval_after >= 0 ? "+" + (m.eval_after / 100).toFixed(2) : (m.eval_after / 100).toFixed(2));
  const chip = $("coach-eval");
  chip.hidden = false;
  chip.textContent = ev;
  chip.style.color = m.eval_after >= 0 ? "#15200c" : "#fff";
  chip.style.background = m.eval_after >= 0 ? "#81b64c" : "#c93b3b";
  $("coach-text").textContent = m.explanation || "";
  $("coach-text").classList.toggle("hidden", !m.explanation);
  $("btn-explain").disabled = false;
  $("btn-best").disabled = false;
  $("btn-next-moment").disabled = false;
}

// subtle var shorthand
function varRgba(r, g, b, a = 0.22) { return `rgba(${r},${g},${b},${a})`; }

function highlightMove(idx) {
  document.querySelectorAll(".ml-move.current").forEach((el) => el.classList.remove("current"));
  if (idx < 0) return;
  const el = document.querySelector(`.ml-move[data-idx="${idx}"]`);
  if (el) {
    el.classList.add("current");
    scrollMoveIntoView(el);
  }
}

function scrollMoveIntoView(el) {
  const target = el || document.querySelector(".ml-move.current");
  if (!target) return;
  const list = $("movelist");
  if (!list) return;
  const listRect = list.getBoundingClientRect();
  const tRect = target.getBoundingClientRect();
  if (tRect.bottom > listRect.bottom || tRect.top < listRect.top) {
    list.scrollTop += tRect.top - listRect.top - (listRect.height / 2) + tRect.height / 2;
  }
}

function step(d) { gotoPly(S.ply + d); }

function jumpMistakes(dir) {
  if (!S.data) return;
  stopPlay();
  const targets = S.data.moves
    .map((m, i) => ({ m, i }))
    .filter(({ m }) => ["blunder", "mistake", "missed_win", "inaccuracy"].includes(m.label))
    .map(({ i }) => i + 1);
  if (!targets.length) return;
  if (dir > 0) {
    const next = targets.find((t) => t > S.ply);
    gotoPly(next !== undefined ? next : targets[0]);
  } else {
    const prev = [...targets].reverse().find((t) => t < S.ply);
    gotoPly(prev !== undefined ? prev : targets[targets.length - 1]);
  }
}

// ============================== Playback ==============================
function stopPlay() {
  if (S.playTimer) { clearInterval(S.playTimer); S.playTimer = null; }
  S.playing = false;
  const btn = $("btn-play");
  if (btn) { btn.classList.remove("on"); btn.textContent = "▶"; }
}
function startPlay() {
  if (!S.data || S.data.moves.length === 0) return;
  if (S.playing) return;
  S.playing = true;
  const btn = $("btn-play");
  btn.classList.add("on"); btn.textContent = "⏸";
  S.playTimer = setInterval(() => {
    if (S.ply >= S.data.positions.length - 1) {
      stopPlay();
      return;
    }
    step(1);
  }, 700);
}
function togglePlay() {
  if ($("view-board") && !$("view-board").classList.contains("hidden")) return;
  if (S.playing) stopPlay(); else startPlay();
}

$("btn-first").addEventListener("click", () => { stopPlay(); gotoPly(0); });
$("btn-prev").addEventListener("click", () => {
  stopPlay();
  if (S.pvState) { gotoPly(S.ply); return; }
  step(-1);
});
$("btn-next").addEventListener("click", () => {
  stopPlay();
  if (S.pvState) { gotoPly(S.ply); return; }
  step(1);
});
$("btn-last").addEventListener("click", () => { stopPlay(); gotoPly(S.data ? S.data.positions.length - 1 : 0); });
$("btn-play").addEventListener("click", togglePlay);
$("btn-flip").addEventListener("click", () => {
  stopPlay();
  S.flipped = !S.flipped;
  S.reviewBoard.orientation(S.flipped ? "black" : "white");
  fitBoard();
  if (S.data) {
    updatePlayerBars(S.ply);
    if (S.pvState) renderPvStep(S.pvState.step);
    else if (S.ply > 0) gotoPly(S.ply);  // redraw arrow & symbol
  }
});
$("btn-mistakes").addEventListener("click", () => jumpMistakes(1));

$("btn-pv-prev").addEventListener("click", () => {
  if (!S.pvState) return;
  renderPvStep(S.pvState.step - 1);
});
$("btn-pv-next").addEventListener("click", () => {
  if (!S.pvState) return;
  renderPvStep(S.pvState.step + 1);
});

// ============================== Keyboard ==============================
document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT") return;
  if ($("view-board") && !$("view-board").classList.contains("hidden")) return;
  switch (e.key) {
    case "ArrowLeft":
      e.preventDefault(); stopPlay();
      if (S.pvState) gotoPly(S.ply);
      else step(-1);
      break;
    case "ArrowRight":
      e.preventDefault(); stopPlay();
      if (S.pvState) gotoPly(S.ply);
      else step(1);
      break;
    case "ArrowUp": e.preventDefault(); stopPlay(); jumpMistakes(-1); break;
    case "ArrowDown": e.preventDefault(); stopPlay(); jumpMistakes(1); break;
    case " ": e.preventDefault(); togglePlay(); break;
  }
});

// ============================== Coach actions ==============================
$("btn-explain").addEventListener("click", () => {
  const detail = $("coach-text");
  detail.classList.toggle("hidden");
});
$("btn-best").addEventListener("click", async () => {
  if (!S.data || S.ply < 1) return;
  const btn = $("btn-best");
  const box = $("deep-lines");
  const boardEl = document.getElementById("board");
  btn.disabled = true;
  btn.textContent = "★ Analyzing… (1–3 s)";
  box.classList.remove("hidden");
  box.innerHTML = '<div class="deep-line"><span class="ln">Stockfish is searching deeper…</span></div>';
  try {
    const fen = S.data.positions[S.ply - 1];  // position BEFORE the move
    const res = await fetch("/api/deep", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fen }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Deep analysis failed");

    box.innerHTML = "";
    data.lines.forEach((l, i) => {
      const div = document.createElement("div");
      div.className = "deep-line";
      const ev = evalText(l.cp, l.mate);
      div.innerHTML = `<span class="ev">${i === 0 ? "▸ " : ""}${ev}</span>
                       <span class="ln">${(l.pv || []).join(" ") || l.san || ""}</span>`;
      box.appendChild(div);
    });

    const best = data.lines[0];
    if (!best || !best.move) throw new Error("No best move found");

    // Build up to 4 moves: the Best move + up to 3 follow-up moves after it.
    const pvUci = (best.pv_uci && best.pv_uci.length) ? best.pv_uci : [best.move];
    const pvExp = best.pv_explanations || [];
    const pvMoves = [];
    let curFen = fen;
    for (let i = 0; i < Math.min(pvUci.length, 4); i++) {
      const m = applyMove(curFen, pvUci[i]);
      if (!m) break;
      m.explanation = pvExp[i] || "";
      pvMoves.push(m);
      curFen = m.fen;
    }
    if (!pvMoves.length) throw new Error("Could not play the best move");

    // Eval bar for the position right after the best move.
    const evRes = await fetch("/api/eval", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fen: pvMoves[0].fen }),
    });
    const evData = await evRes.json();
    if (!evRes.ok) throw new Error(evData.error || "Eval failed");
    const evBest = (evData.lines && evData.lines[0]) || best;

    S.pvState = {
      moves: pvMoves,
      step: 0,
      cp: evBest.cp,
      mate: evBest.mate,
    };
    renderPvStep(0);
  } catch (e) {
    exitPvMode();
    box.innerHTML = "";
    const row = document.createElement("div");
    row.className = "deep-line";
    const span = document.createElement("span");
    span.className = "ln";
    span.textContent = e.message;
    row.appendChild(span);
    box.appendChild(row);
  } finally {
    btn.disabled = false;
    btn.textContent = "★ Best";
  }
});

/* Render a step inside the Best-line preview (0 = best move, 1..3 = follow-ups). */
function renderPvStep(stepIdx) {
  if (!S.pvState || !S.pvState.moves.length) return;
  const moves = S.pvState.moves;
  const idx = Math.max(0, Math.min(moves.length - 1, stepIdx));
  S.pvState.step = idx;
  const cur = moves[idx];
  const nextMv = idx + 1 < moves.length ? moves[idx + 1] : null;

  const boardEl = document.getElementById("board");
  boardEl.dataset.orientation = S.reviewBoard.orientation();
  S.reviewBoard.position(cur.fen);
  clearSymbols(boardEl);
  clearMarks(boardEl);
  clearArrows(boardEl);

  markSquares(boardEl, cur.uci.slice(0, 2), cur.uci.slice(2, 4), false);
  drawArrow(boardEl, cur.uci.slice(0, 2), cur.uci.slice(2, 4), LABEL_COLORS.best, {
    clear: true,
    opacity: 0.48,
  });
  if (nextMv) {
    drawArrow(boardEl, nextMv.uci.slice(0, 2), nextMv.uci.slice(2, 4), LABEL_COLORS.great, {
      clear: false,
      opacity: 0.92,
      badge: String(idx + 2),
    });
  }
  if (idx === 0) {
    drawMoveSymbol(boardEl, cur.uci.slice(2, 4), "best");
  }

  $("pv-nav").classList.remove("hidden");
  $("btn-pv-prev").disabled = idx === 0;
  $("btn-pv-next").disabled = idx >= moves.length - 1;
  const followTotal = moves.length - 1;
  $("pv-step-label").textContent = idx === 0
    ? `Best: ${cur.san} (0/${followTotal} after)`
    : `After best ${idx}/${followTotal}: ${cur.san}`;

  setEvalBar("evalbar-white", "evalbar-text", S.pvState.cp, S.pvState.mate);
  showBestCoach(cur.san, S.pvState.cp, S.pvState.mate, cur.turn, moves, idx);
}

/* Apply a UCI move to a FEN using chess.js. Returns { san, uci, fen, turn } or null. */
function applyMove(fen, uci) {
  const game = new Chess(fen);
  const mv = { from: uci.slice(0, 2), to: uci.slice(2, 4) };
  if (uci.length === 5) mv.promotion = uci[4];
  const move = game.move(mv);
  if (!move) return null;
  return { san: move.san, uci, fen: game.fen(), turn: game.turn() };
}

/* Coach overlay for a step inside the engine's Best continuation. */
function showBestCoach(san, cp, mate, turn, pvMoves, idx) {
  const icon = $("coach-icon");
  icon.hidden = false;
  icon.src = ICON_PATHS.best;
  $("coach-label").textContent = idx === 0 ? "Best" : `Line +${idx}`;
  $("coach-label").className = "move-badge best";
  const nextToMove = turn === "w" ? "White" : "Black";
  const nextMv = pvMoves && pvMoves[idx + 1] ? pvMoves[idx + 1].san : null;
  const nextReply = nextMv ? ` · Next (${nextToMove}): ${nextMv}` : ` — ${nextToMove} to move`;
  $("coach-move").textContent = `${idx === 0 ? "Best" : "Engine"}: ${san}${nextReply}`;
  const chip = $("coach-eval");
  chip.hidden = false;
  chip.textContent = evalText(cp, mate);
  chip.style.color = cp >= 0 ? "#15200c" : "#fff";
  chip.style.background = cp >= 0 ? "#81b64c" : "#c93b3b";
  $("coach-text").classList.remove("hidden");
  const curExp = pvMoves && pvMoves[idx] ? pvMoves[idx].explanation : "";
  const lineStr = (pvMoves || []).map((m) => m.san).join(" → ");
  $("coach-text").textContent = curExp
    ? `${curExp} (Press ← or → to return to the original game.)`
    : `Engine line: ${lineStr}. Press ← or → to return to the original game.`;
  $("btn-explain").disabled = true;
  $("btn-best").disabled = false;
  $("btn-next-moment").disabled = false;
}
$("btn-next-moment").addEventListener("click", () => {
  stopPlay();
  if (!S.data) return;
  const targets = S.data.moves
    .map((m, i) => ({ m, i }))
    .filter(({ m }) => ["blunder", "mistake", "missed_win", "brilliant", "great"].includes(m.label))
    .map(({ i }) => i + 1);
  if (!targets.length) return;
  const next = targets.find((t) => t > S.ply);
  gotoPly(next !== undefined ? next : targets[0]);
});

// ============================== Move list ==============================
function renderMoveList() {
  const el = $("movelist");
  el.innerHTML = "";
  const moves = S.data.moves;
  for (let i = 0; i < moves.length; i += 2) {
    const num = document.createElement("div");
    num.className = "ml-num";
    num.textContent = (i / 2 + 1) + ".";
    el.appendChild(num);
    el.appendChild(mlCell(moves[i], i));
    if (i + 1 < moves.length) el.appendChild(mlCell(moves[i + 1], i + 1));
    else el.appendChild(document.createElement("div"));
  }
}

function mlCell(m, idx) {
  const div = document.createElement("div");
  div.className = "ml-move";
  div.dataset.idx = idx;
  const clk = m.clock ? `<span class="ml-clk">${formatClock(m.clock)}</span>` : "";
  div.innerHTML = `<img class="mi" src="${iconFor(m.label)}" alt=""> <span>${m.san}</span>${clk}`;
  div.title = `${m.label_text} — loss ${m.loss}cp`;
  div.addEventListener("click", () => { stopPlay(); gotoPly(idx + 1); });
  return div;
}

// ============================== Key moments ==============================
function renderKeyMoments(moments) {
  const el = $("key-moments");
  el.innerHTML = "";
  if (!moments.length) {
    el.innerHTML = '<div style="color:var(--muted);font-size:12px">No key moments.</div>';
    return;
  }
  for (const mo of moments) {
    const div = document.createElement("div");
    div.className = "moment " + mo.label;
    div.innerHTML = `<img class="mi" src="${iconFor(mo.label)}" alt="">
                     <span class="mv">${mo.san}</span>
                     <span class="lb">${mo.label_text}</span>`;
    div.title = mo.explanation;
    div.addEventListener("click", () => { stopPlay(); gotoPly(mo.ply); });
    el.appendChild(div);
  }
}

// ============================== Eval graph ==============================
function drawEvalGraph(graph) {
  const canvas = $("eval-graph");
  if (!canvas) return;
  const dpr = window.devicePixelRatio || 1;
  const cssW = canvas.clientWidth || canvas.parentElement.clientWidth - 16;
  const cssH = 56;
  canvas.width = cssW * dpr;
  canvas.height = cssH * dpr;
  canvas.style.width = cssW + "px";
  canvas.style.height = cssH + "px";
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  ctx.fillStyle = "#3d3a37";
  ctx.fillRect(0, 0, cssW, cssH);
  ctx.fillStyle = "#e8e6e3";
  ctx.fillRect(0, 0, cssW, cssH / 2);

  if (!graph.length) return;
  const n = graph.length;
  const x = (i) => (i / Math.max(1, n - 1)) * cssW;
  const y = (cp) => cssH / 2 - (cp / 800) * (cssH / 2);

  ctx.beginPath();
  ctx.moveTo(0, cssH / 2);
  graph.forEach((g, i) => ctx.lineTo(x(i), y(g.cp)));
  ctx.lineTo(cssW, cssH / 2);
  ctx.closePath();
  ctx.fillStyle = "rgba(70,70,70,.55)";
  ctx.fill();

  ctx.beginPath();
  graph.forEach((g, i) => (i ? ctx.lineTo(x(i), y(g.cp)) : ctx.moveTo(x(i), y(g.cp))));
  ctx.strokeStyle = "#555";
  ctx.lineWidth = 1.5;
  ctx.stroke();

  graph.forEach((g, i) => {
    if (["blunder", "mistake", "missed_win"].includes(g.label) ||
        ["brilliant", "great"].includes(g.label)) {
      ctx.beginPath();
      ctx.arc(x(i), y(g.cp), 3, 0, Math.PI * 2);
      ctx.fillStyle = LABEL_COLORS[g.label] || "#fff";
      ctx.fill();
    }
  });

  ctx.beginPath();
  ctx.moveTo(0, cssH / 2);
  ctx.lineTo(cssW, cssH / 2);
  ctx.strokeStyle = "rgba(0,0,0,.35)";
  ctx.lineWidth = 1;
  ctx.stroke();

  canvas._graph = graph;
  canvas._cssW = cssW;
}

$("eval-graph").addEventListener("click", (e) => {
  const canvas = e.target;
  if (!canvas._graph) return;
  const rect = canvas.getBoundingClientRect();
  const frac = (e.clientX - rect.left) / rect.width;
  const idx = Math.round(frac * (canvas._graph.length - 1));
  stopPlay();
  gotoPly(idx + 1);
});

// ============================== Deep analysis ==============================

// ============================== Analysis board ==============================
function initAnalysisBoard() {
  S.abBoard = makeBoard("ab-board", {
    draggable: true,
    onDrop: onAbDrop,
    onSnapEnd: () => S.abBoard.position(S.abChess.fen()),
  });
  S.abChess = new Chess();
  S.abHistory = [S.abChess.fen()];
  S.abMoves = [];
  renderAbMoveList();
  requestEval(S.abChess.fen(), null);
}

function onAbDrop(source, target) {
  clearArrows(document.getElementById("ab-board"));
  const move = S.abChess.move({ from: source, to: target, promotion: "q" });
  if (!move) return "snapback";
  S.abHistory.push(S.abChess.fen());
  S.abMoves.push(move.san);
  renderAbMoveList();
  requestEval(S.abChess.fen(), move.san);
  return undefined;
}

function requestEval(fen, lastSan) {
  clearTimeout(S.abTimer);
  $("ab-move").textContent = lastSan ? "Your move: " + lastSan : "Position";
  $("ab-text").textContent = "⏳ Stockfish is thinking…";
  S.abTimer = setTimeout(async () => {
    try {
      const res = await fetch("/api/eval", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fen }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Eval failed");
      renderAbEval(data, lastSan);
    } catch (e) {
      $("ab-text").textContent = "Engine error: " + e.message;
    }
  }, 150);
}

function renderAbEval(data, lastSan) {
  const lines = data.lines || [];
  const best = lines[0];
  if (!best) { $("ab-text").textContent = "No moves left — game over."; return; }

  setEvalBar("ab-evalbar-white", "ab-evalbar-text", best.cp, best.mate);

  const game = S.abChess;
  const over = game.game_over();
  let text;
  if (game.in_checkmate()) {
    text = "Checkmate!";
  } else if (over) {
    text = "Drawn position (" + (game.in_stalemate() ? "stalemate" : "draw") + ").";
  } else {
    const ev = best.mate !== null && best.mate !== undefined
      ? (best.mate > 0 ? "White mates in " + best.mate : "Black mates in " + Math.abs(best.mate))
      : (Math.abs(best.cp / 100).toFixed(2) + " pawns for " + (best.cp >= 0 ? "White" : "Black"));
    const toMove = game.turn() === "w" ? "White" : "Black";
    text = `Best for ${toMove}: ${best.san} — ${ev}. Play it, or try your own move and the engine adapts.`;
  }
  $("ab-label").textContent = game.turn() === "w" ? "White to move" : "Black to move";
  $("ab-label").className = "move-badge best";
  $("ab-text").textContent = text;

  const box = $("ab-lines");
  box.innerHTML = "";
  lines.forEach((l, i) => {
    const div = document.createElement("div");
    div.className = "deep-line";
    const ev = l.mate !== null && l.mate !== undefined
      ? (l.mate > 0 ? "M" + l.mate : "M" + Math.abs(l.mate))
      : ((l.cp / 100 >= 0 ? "+" : "") + (l.cp / 100).toFixed(2));
    div.innerHTML = `<span class="ev">${i === 0 ? "▸ " : ""}${ev}</span>
                     <span class="ln">${(l.pv || []).join(" ") || l.san || ""}</span>`;
    box.appendChild(div);
  });

  const boardEl = document.getElementById("ab-board");
  boardEl.dataset.orientation = S.abBoard.orientation();
  if (best.move && !over) {
    drawArrow(boardEl, best.move.slice(0, 2), best.move.slice(2, 4), LABEL_COLORS.best);
  }
}

function renderAbMoveList() {
  const el = $("ab-movelist");
  el.innerHTML = "";
  for (let i = 0; i < S.abMoves.length; i += 2) {
    const num = document.createElement("div");
    num.className = "ml-num";
    num.textContent = (i / 2 + 1) + ".";
    el.appendChild(num);
    const w = document.createElement("div");
    w.className = "ml-move";
    w.textContent = S.abMoves[i];
    el.appendChild(w);
    if (i + 1 < S.abMoves.length) {
      const b = document.createElement("div");
      b.className = "ml-move";
      b.textContent = S.abMoves[i + 1];
      el.appendChild(b);
    } else el.appendChild(document.createElement("div"));
  }
}

$("ab-reset").addEventListener("click", () => resetAb(true));
$("ab-start").addEventListener("click", () => resetAb(true));
$("ab-undo").addEventListener("click", () => {
  if (S.abHistory.length <= 1) return;
  S.abHistory.pop();
  S.abMoves.pop();
  S.abChess = new Chess(S.abHistory[S.abHistory.length - 1]);
  S.abBoard.position(S.abChess.fen());
  renderAbMoveList();
  requestEval(S.abChess.fen(), null);
});
$("ab-flip").addEventListener("click", () => {
  S.abBoard.flip();
});

function resetAb(evaluate) {
  S.abChess = new Chess();
  S.abHistory = [S.abChess.fen()];
  S.abMoves = [];
  S.abBoard.position("start");
  clearArrows(document.getElementById("ab-board"));
  renderAbMoveList();
  if (evaluate) requestEval(S.abChess.fen(), null);
}

// ============================== Init ==============================
// Engine health check on page load
const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
fetch("/api/eval", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ fen: START_FEN }),
}).then(() => {
  $("engine-status").textContent = "● engine ready";
  $("engine-status").classList.add("ok");
}).catch(() => {
  $("engine-status").textContent = "● engine offline";
});
