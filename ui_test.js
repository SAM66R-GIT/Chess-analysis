// ui_test.js — drive headless Chrome via CDP: load the app, import a game,
// wait for the review to render, capture console errors + a screenshot.
// Usage: node ui_test.js <gameUrl> <screenshotPng>

const fs = require("fs");
const http = require("http");

const GAME_URL = process.argv[2] || "https://www.chess.com/game/live/188467812650";
const SHOT = process.argv[3] || "ui_test.png";
const CDP_PORT = 9222;

function get(path, method = "GET") {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: "127.0.0.1", port: CDP_PORT, path, method },
      (res) => {
        let body = "";
        res.on("data", (c) => (body += c));
        res.on("end", () => {
          try { resolve(JSON.parse(body)); } catch (e) { reject(new Error(body.slice(0, 200))); }
        });
      }
    );
    req.on("error", reject);
    req.end();
  });
}

async function main() {
  // Open a new tab on the app (PUT required by modern Chrome)
  const target = await get(`/json/new?${encodeURIComponent("http://127.0.0.1:5000/")}`, "PUT");
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  let id = 0;
  const pending = new Map();
  const errors = [];

  ws.addEventListener("message", (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    }
    if (msg.method === "Runtime.exceptionThrown") {
      errors.push("EXCEPTION: " + JSON.stringify(
        msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text
      ).slice(0, 300));
    }
    if (msg.method === "Runtime.consoleAPICalled" &&
        ["error", "warning"].includes(msg.params.type)) {
      errors.push(`CONSOLE.${msg.params.type}: ` +
        msg.params.args.map((a) => a.value || a.description || "").join(" ").slice(0, 300));
    }
    if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error") {
      errors.push("LOG: " + msg.params.entry.text.slice(0, 300));
    }
    if (msg.method === "Network.loadingFailed" && !msg.params.canceled) {
      errors.push("NET FAIL: " + msg.params.errorText + " " + (msg.params.type || ""));
    }
    if (msg.method === "Network.responseReceived" &&
        msg.params.response.status >= 400 &&
        msg.params.response.url.includes("127.0.0.1") === false) {
      errors.push(`NET ${msg.params.response.status}: ${msg.params.response.url.slice(0, 160)}`);
    }
  });

  const send = (method, params = {}) =>
    new Promise((resolve) => {
      const mid = ++id;
      pending.set(mid, resolve);
      ws.send(JSON.stringify({ id: mid, method, params }));
    });

  await new Promise((r) => ws.addEventListener("open", r));
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Log.enable");
  await send("Network.enable");
  await send("Network.setCacheDisabled", { cacheDisabled: true });

  // Wait for page load (cache-busting query so we never get a stale HTML shell)
  await send("Page.navigate", { url: "http://127.0.0.1:5000/?t=" + Date.now() });
  await new Promise((r) => setTimeout(r, 3500));

  const evaluate = async (expression, awaitPromise = true) => {
    const res = await send("Runtime.evaluate", { expression, awaitPromise, returnByValue: true });
    return res.result?.result?.value;
  };

  // Libraries present?
  const libs = await evaluate(`({
    jquery: typeof jQuery !== "undefined",
    chess: typeof Chess !== "undefined",
    board: typeof Chessboard !== "undefined",
    engine: document.getElementById("engine-status").textContent.trim(),
  })`);
  console.log("libs:", JSON.stringify(libs));

  // Fill the import box and click Import & Review
  await evaluate(`
    document.getElementById("game-url").value = ${JSON.stringify(GAME_URL)};
    document.getElementById("btn-import").click();
    true;
  `);

  // Wait for the review grid to appear (analysis of ~100+ moves takes ~20s)
  let ready = false;
  for (let i = 0; i < 60; i++) {
    await new Promise((r) => setTimeout(r, 2000));
    ready = await evaluate(`!document.getElementById("review-grid").classList.contains("hidden")`);
    const err = await evaluate(`document.getElementById("import-error").textContent`);
    if (err) { console.log("IMPORT ERROR:", err); break; }
    if (ready) break;
    const prog = await evaluate(`document.getElementById("progress-text").textContent`);
    console.log("progress:", prog || "(no progress text)");
  }
  console.log("review rendered:", ready);

  if (ready) {
    const summary = await evaluate(`({
      white: document.getElementById("rep-white").textContent,
      black: document.getElementById("rep-black").textContent,
      accW: document.getElementById("acc-white").textContent,
      accB: document.getElementById("acc-black").textContent,
      opening: document.getElementById("rep-opening").textContent,
      result: document.getElementById("rep-result").textContent,
      coach: document.getElementById("coach-text").textContent.slice(0, 90),
      badge: document.getElementById("coach-label").textContent,
      moveCells: document.querySelectorAll(".ml-move").length,
      moments: document.querySelectorAll(".moment").length,
      boardSquares: document.querySelectorAll("#board .square-55d63").length,
      canvasW: document.getElementById("eval-graph").width,
    })`);
    console.log("summary:", JSON.stringify(summary, null, 2));

    // Keyboard nav: press ArrowLeft twice, read coach
    await evaluate(`document.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowLeft", bubbles: true})); true`);
    await evaluate(`document.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowLeft", bubbles: true})); true`);
    await new Promise((r) => setTimeout(r, 600));
    const nav = await evaluate(`document.getElementById("coach-move").textContent`);
    console.log("after 2x ArrowLeft, coach shows:", nav);

    // Screenshot the review (from the top, for a clean shot)
    await evaluate(`window.scrollTo(0, 0); true`);
    await new Promise((r) => setTimeout(r, 400));
    const shot = await send("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(SHOT, Buffer.from(shot.result.data, "base64"));
    console.log("screenshot saved:", SHOT);

    // Switch to analysis board tab and screenshot it too
    await evaluate(`document.getElementById("tab-board").click(); true`);
    await new Promise((r) => setTimeout(r, 4000));
    const ab = await evaluate(`({
      squares: document.querySelectorAll("#ab-board .square-55d63").length,
      text: document.getElementById("ab-text").textContent.slice(0, 90),
      label: document.getElementById("ab-label").textContent,
    })`);
    console.log("analysis board:", JSON.stringify(ab));
    const shot2 = await send("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(SHOT.replace(".png", "_board.png"), Buffer.from(shot2.result.data, "base64"));
    console.log("screenshot saved:", SHOT.replace(".png", "_board.png"));
  }

  console.log("console/page errors:", errors.length ? errors : "NONE");
  ws.close();
}

main().catch((e) => { console.error("TEST FAILED:", e); process.exit(1); });
