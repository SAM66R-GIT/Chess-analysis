"""Flask app: chess.com game review with Stockfish analysis.

Run:  .venv\\Scripts\\python.exe app.py
"""

import os
import threading
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, render_template, request

import analysis
import chesscom
import engine

BASE_DIR = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", 5000))

app = Flask(__name__)
# Pick up template edits without restarting the server
app.config["TEMPLATES_AUTO_RELOAD"] = True


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/import")
def api_import():
    """Fetch a game from chess.com by URL/ID.

    Returns cached review if we have it; otherwise starts the analysis job
    right away (no second chess.com fetch needed).
    """
    data = request.get_json(silent=True) or {}
    try:
        game = chesscom.fetch_game(data.get("url", ""))
    except chesscom.ImportError_ as exc:
        return jsonify({"error": str(exc)}), 400

    game_id = game["id"]
    cached = analysis.load_cache(game_id)
    if cached:
        return jsonify({"game": _game_info(game), "cached": True, "result": cached})

    job_id = engine.start_overview_job(game_id, game["pgn"], game)
    return jsonify({"game": _game_info(game), "cached": False, "job": job_id})


def _game_info(game: dict) -> dict:
    return {
        "id": game["id"],
        "white": game["white"],
        "black": game["black"],
        "result": game["result"],
        "url": game["url"],
    }


@app.post("/api/analyze")
def api_analyze():
    """Start the overview analysis job for a game (import first)."""
    data = request.get_json(silent=True) or {}
    url = data.get("url", "")
    game_id = data.get("id", "")

    # Reuse cache if present
    if game_id:
        cached = analysis.load_cache(game_id)
        if cached:
            return jsonify({"job": None, "cached": True, "result": cached})

    try:
        game = chesscom.fetch_game(url or game_id)
    except chesscom.ImportError_ as exc:
        return jsonify({"error": str(exc)}), 400

    cached = analysis.load_cache(game["id"])
    if cached:
        return jsonify({"job": None, "cached": True, "result": cached})

    job_id = engine.start_overview_job(game["id"], game["pgn"], game)
    return jsonify({"job": job_id, "cached": False})


@app.get("/api/analyze/status")
def api_analyze_status():
    job_id = request.args.get("job", "")
    job = engine.get_job(job_id)
    if job is None:
        return jsonify({"error": "Unknown job"}), 404
    if job["status"] == "done":
        return jsonify({"status": "done", "result": job["result"]})
    return jsonify({
        "status": job["status"],
        "done": job["done"],
        "total": job["total"],
        "current": job["current"],
        "error": job["error"],
    })


@app.get("/api/game/<game_id>")
def api_game(game_id):
    cached = analysis.load_cache(game_id)
    if cached is None:
        return jsonify({"error": "Not analyzed yet"}), 404
    return jsonify(cached)


@app.post("/api/deep")
def api_deep():
    """Deep (1-3 s) analysis of one position - triggered when a move is clicked."""
    data = request.get_json(silent=True) or {}
    fen = data.get("fen", "")
    try:
        result = engine.deep_analyse(fen)
        return jsonify(result)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 400


@app.post("/api/eval")
def api_eval():
    """Fast (~0.3 s) eval for the interactive analysis board."""
    data = request.get_json(silent=True) or {}
    fen = data.get("fen", "")
    if not fen:
        return jsonify({"error": "Missing fen"}), 400
    try:
        result = engine.quick_analyse(fen)
        return jsonify(result)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 400


def _open_browser():
    if not os.environ.get("PORT"):
        webbrowser.open(f"http://127.0.0.1:{PORT}")


if __name__ == "__main__":
    if not os.environ.get("PORT"):
        threading.Timer(1.0, _open_browser).start()
    print(f"\n  Chess Review running at http://0.0.0.0:{PORT}\n")
    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)
