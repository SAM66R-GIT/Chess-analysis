// ui_test2.js — interaction tests: deep-analyze button + dragging a piece on
// the analysis board to trigger an engine reply.
// Usage: node ui_test2.js <gameUrl>

const fs = require("fs");
const http = require("http");

const GAME_URL = process.argv[2] || "https://www.chess.com/game/live/188467812650";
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
    if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
      errors.push("CONSOLE.error: " +
        msg.params.args.map((a) => a.value || a.description || "").join(" ").slice(0, 300));
    }
    if (msg.method === "Network.loadingFailed" && !msg.params.canceled) {
      errors.push("NET FAIL: " + msg.params.errorText + " " + (msg.params.type || ""));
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
  await send("Network.enable");
  await send("Network.setCacheDisabled", { cacheDisabled: true });

  await send("Page.navigate", { url: "http://127.0.0.1:5000/?t=" + Date.now() });
  await new Promise((r) => setTimeout(r, 3000));

  const evaluate = async (expression, awaitPromise = true) => {
    const res = await send("Runtime.evaluate", { expression, awaitPromise, returnByValue: true });
    return res.result?.result?.value;
  };

  // Import the game (cached now -> instant review)
  await evaluate(`
    document.getElementById("game-url").value = ${JSON.stringify(GAME_URL)};
    document.getElementById("btn-import").click();
    true;
  `);
  let ready = false;
  for (let i = 0; i < 60; i++) {
    await new Promise((r) => setTimeout(r, 2000));
    ready = await evaluate(`!document.getElementById("review-grid").classList.contains("hidden")`);
    if (ready) break;
    const err = await evaluate(`document.getElementById("import-error").textContent`);
    if (err) { console.log("IMPORT ERROR:", err); break; }
    if (i % 5 === 0) {
      const prog = await evaluate(`document.getElementById("progress-text").textContent`);
      console.log("waiting…", prog || "(no progress yet)");
    }
  }
  console.log("review rendered:", ready);
  if (!ready) throw new Error("review never rendered");

  // ---- Test 1: deep-analyze button ----
  const deepVisible = await evaluate(`!document.getElementById("btn-deep").classList.contains("hidden")`);
  console.log("deep button visible:", deepVisible);
  if (deepVisible) {
    await evaluate(`document.getElementById("btn-deep").click(); true`);
    let deepText = "";
    for (let i = 0; i < 10; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      deepText = await evaluate(`document.getElementById("deep-lines").textContent`);
      if (deepText && !deepText.includes("searching deeper")) break;
    }
    console.log("deep lines:", JSON.stringify(deepText.slice(0, 160)));
  }

  // ---- Test 2: drag e2 -> e4 on the analysis board ----
  await evaluate(`document.getElementById("tab-board").click(); true`);
  await new Promise((r) => setTimeout(r, 2500));

  // Get screen coordinates of the e2 and e4 squares
  const coords = await evaluate(`(() => {
    const a = document.querySelector("#ab-board .square-e2").getBoundingClientRect();
    const b = document.querySelector("#ab-board .square-e4").getBoundingClientRect();
    return { x1: a.x + a.width/2, y1: a.y + a.height/2, x2: b.x + b.width/2, y2: b.y + b.height/2 };
  })()`);
  console.log("drag coords:", JSON.stringify(coords));

  const drag = async (x1, y1, x2, y2) => {
    await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: x1, y: y1, button: "none" });
    await send("Input.dispatchMouseEvent", { type: "mousePressed", x: x1, y: y1, button: "left", clickCount: 1 });
    // small intermediate moves so the drag handler registers movement
    for (let t = 1; t <= 5; t++) {
      await send("Input.dispatchMouseEvent", {
        type: "mouseMoved",
        x: x1 + ((x2 - x1) * t) / 5,
        y: y1 + ((y2 - y1) * t) / 5,
        button: "left",
      });
      await new Promise((r) => setTimeout(r, 30));
    }
    await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: x2, y: y2, button: "left", clickCount: 1 });
  };

  await drag(coords.x1, coords.y1, coords.x2, coords.y2);
  await new Promise((r) => setTimeout(r, 4000));  // wait for eval round-trip

  const after = await evaluate(`({
    moves: document.getElementById("ab-movelist").textContent.trim(),
    label: document.getElementById("ab-label").textContent,
    coach: document.getElementById("ab-move").textContent,
    text: document.getElementById("ab-text").textContent.slice(0, 140),
    lines: document.getElementById("ab-lines").textContent.slice(0, 140),
    evalText: document.getElementById("ab-evalbar-text").textContent,
    arrow: document.querySelectorAll("#ab-board .arrow-overlay").length,
  })`);
  console.log("after drag e2-e4:", JSON.stringify(after, null, 2));

  const shot = await send("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync("ui_test2_drag.png", Buffer.from(shot.result.data, "base64"));
  console.log("screenshot saved: ui_test2_drag.png");

  console.log("errors:", errors.length ? errors : "NONE");
  ws.close();
  // leave the browser tab open? close it:
  await get("/json/close/" + target.id, "PUT").catch(() => {});
}

main().catch((e) => { console.error("TEST FAILED:", e); process.exit(1); });
