/* board.js — shared board helpers for review + analysis views */

const PIECE_THEME = "/static/vendor/img/chesspieces/wikipedia/{piece}.png";

const ICON_PATHS = {
  brilliant: "/static/icons/brilliant.svg",
  great: "/static/icons/great.svg",
  best: "/static/icons/best.svg",
  excellent: "/static/icons/excellent.svg",
  good: "/static/icons/good.svg",
  book: "/static/icons/book.svg",
  inaccuracy: "/static/icons/inaccuracy.svg",
  mistake: "/static/icons/mistake.svg",
  miss: "/static/icons/miss.svg",
  blunder: "/static/icons/blunder.svg",
  missed_win: "/static/icons/blunder.svg",
};

function makeBoard(elId, opts) {
  return Chessboard(elId, Object.assign({
    pieceTheme: PIECE_THEME,
    position: "start",
    draggable: false,
    showNotation: true,
  }, opts || {}));
}

/* Convert a cp eval (White perspective) into bar height % + display text.
   Bar is "how much White is winning" (0% = black winning, 100% = white). */
function evalToBar(cp, mate) {
  if (mate !== null && mate !== undefined) {
    return mate > 0 ? 100 : 0;
  }
  const clamped = Math.max(-800, Math.min(800, cp));
  const pct = 50 + (clamped / 800) * 50;
  return pct;
}

function evalText(cp, mate) {
  if (mate !== null && mate !== undefined) {
    return mate > 0 ? "M" + mate : "-M" + Math.abs(mate);
  }
  const pawns = (cp / 100).toFixed(1);
  return cp >= 0 ? "+" + pawns : pawns;
}

function setEvalBar(barId, textId, cp, mate) {
  const bar = document.getElementById(barId);
  const txt = document.getElementById(textId);
  if (bar) bar.style.height = evalToBar(cp, mate) + "%";
  if (txt) txt.textContent = evalText(cp, mate);
}

/* Draw an arrow on the board (chessboard.js has no arrow API — overlay SVG).
   opts: { clear = true, opacity = 0.85, dashed = false, badge = "" } */
function drawArrow(boardEl, from, to, color, opts) {
  const cfg = Object.assign({ clear: true, opacity: 0.85, dashed: false, badge: "" }, opts || {});
  if (cfg.clear) clearArrows(boardEl);
  if (!from || !to || from === to) return;
  const boardRect = boardEl.getBoundingClientRect();
  const sqW = boardRect.width / 8;
  const sqH = boardRect.height / 8;
  if (!sqW || !sqH) return;

  const orientation = boardEl.dataset.orientation || "white";
  function center(square) {
    const file = square.charCodeAt(0) - 97;
    const rank = parseInt(square[1], 10) - 1;
    let x = file, y = 7 - rank;
    if (orientation === "black") { x = 7 - file; y = rank; }
    return { cx: (x + 0.5) * sqW, cy: (y + 0.5) * sqH };
  }

  const a = center(from), b = center(to);
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("class", "arrow-overlay");
  Object.assign(svg.style, {
    position: "absolute", left: 0, top: 0, width: "100%", height: "100%",
    pointerEvents: "none", zIndex: 20,
  });

  const dx = b.cx - a.cx, dy = b.cy - a.cy;
  const len = Math.hypot(dx, dy);
  if (!len) return;
  const head = Math.min(16, sqW * 0.4);
  const ux = dx / len, uy = dy / len;
  const end = { x: b.cx - ux * head * 0.6, y: b.cy - uy * head * 0.6 };

  const line = document.createElementNS(svgNS, "line");
  line.setAttribute("x1", a.cx); line.setAttribute("y1", a.cy);
  line.setAttribute("x2", end.x); line.setAttribute("y2", end.y);
  line.setAttribute("stroke", color);
  line.setAttribute("stroke-width", Math.max(5, sqW * 0.16));
  line.setAttribute("stroke-linecap", "round");
  line.setAttribute("opacity", String(cfg.opacity));
  if (cfg.dashed) line.setAttribute("stroke-dasharray", "8 6");
  svg.appendChild(line);

  const headLen = Math.min(18, sqW * 0.45);
  const perpX = -uy, perpY = ux;
  const tipX = b.cx - ux * head * 0.1, tipY = b.cy - uy * head * 0.1;
  const baseX = tipX - ux * headLen, baseY = tipY - uy * headLen;
  const tri = document.createElementNS(svgNS, "polygon");
  tri.setAttribute("points", [
    `${tipX},${tipY}`,
    `${baseX + perpX * headLen * 0.5},${baseY + perpY * headLen * 0.5}`,
    `${baseX - perpX * headLen * 0.5},${baseY - perpY * headLen * 0.5}`,
  ].join(" "));
  tri.setAttribute("fill", color);
  tri.setAttribute("opacity", String(Math.min(1, cfg.opacity + 0.08)));
  svg.appendChild(tri);

  if (cfg.badge) {
    const r = Math.max(8, sqW * 0.17);
    const mx = (a.cx + end.x) / 2;
    const my = (a.cy + end.y) / 2;
    const circle = document.createElementNS(svgNS, "circle");
    circle.setAttribute("cx", mx);
    circle.setAttribute("cy", my);
    circle.setAttribute("r", r);
    circle.setAttribute("fill", "#1e1c1a");
    circle.setAttribute("stroke", color);
    circle.setAttribute("stroke-width", "2");
    svg.appendChild(circle);

    const text = document.createElementNS(svgNS, "text");
    text.setAttribute("x", mx);
    text.setAttribute("y", my);
    text.setAttribute("text-anchor", "middle");
    text.setAttribute("dominant-baseline", "central");
    text.setAttribute("fill", "#fff");
    text.setAttribute("font-size", Math.max(10, Math.round(r * 1.15)));
    text.setAttribute("font-weight", "800");
    text.setAttribute("font-family", "Segoe UI, sans-serif");
    text.textContent = cfg.badge;
    svg.appendChild(text);
  }

  boardEl.style.position = "relative";
  boardEl.appendChild(svg);
}

function clearArrows(boardEl) {
  if (!boardEl) return;
  boardEl.querySelectorAll(".arrow-overlay").forEach((el) => el.remove());
}

/* Overlay a move-quality symbol badge on top of the piece sitting on `toSquare`. */
function drawMoveSymbol(boardEl, toSquare, label) {
  const iconPath = ICON_PATHS[label];
  if (!iconPath || !boardEl || !toSquare) return;
  const sqEl = boardEl.querySelector(`.square-${toSquare}`);
  if (!sqEl) return;
  const rect = sqEl.getBoundingClientRect();
  const boardRect = boardEl.getBoundingClientRect();
  const size = Math.min(rect.width, rect.height) * 0.55;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "move-symbol-overlay symbol-" + label);
  svg.setAttribute("data-label", label);
  Object.assign(svg.style, {
    position: "absolute",
    left: (rect.left - boardRect.left + rect.width - size * 0.82) + "px",
    top: (rect.top - boardRect.top + 5) + "px",
    width: size + "px",
    height: size + "px",
    pointerEvents: "none",
    zIndex: 25,
    overflow: "visible",
  });
  const img = document.createElementNS("http://www.w3.org/2000/svg", "image");
  img.setAttribute("href", iconPath);
  img.setAttribute("width", "100%");
  img.setAttribute("height", "100%");
  img.setAttribute("preserveAspectRatio", "xMidYMid meet");
  svg.appendChild(img);
  boardEl.style.position = "relative";
  boardEl.appendChild(svg);
}

/* Remove all move-symbol overlays from the board. */
function clearSymbols(boardEl) {
  if (!boardEl) return;
  boardEl.querySelectorAll(".move-symbol-overlay").forEach((el) => el.remove());
}

/* Mark the from/to squares of the last move (optional danger tint) */
function markSquares(boardEl, from, to, isDanger) {
  clearMarks(boardEl);
  if (!boardEl) return;
  [from, to].forEach((sq) => {
    if (!sq) return;
    const el = boardEl.querySelector(`.square-${sq}`);
    if (el) el.classList.add(isDanger ? "sq-danger" : "sq-last");
  });
}

function clearMarks(boardEl) {
  if (!boardEl) return;
  boardEl.querySelectorAll(".sq-last, .sq-danger").forEach((el) => {
    el.classList.remove("sq-last", "sq-danger");
  });
}

const LABEL_COLORS = {
  brilliant: "#1baca4", great: "#4b9fd6", best: "#81b64c",
  excellent: "#81b64c", good: "#95b776", book: "#9d8670", inaccuracy: "#ffb02e",
  mistake: "#ff6b6b", blunder: "#e02828", missed_win: "#e02828",
};
