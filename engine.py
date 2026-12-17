"""Stockfish engine management and analysis jobs.

Two analysis modes:
  - overview pass: ~150 ms per position, runs in a background thread with
    progress reporting (full game in ~10-15 s)
  - deep pass: 1-3 s for a single position, triggered when the user clicks
"""

import shutil
import threading
import time
import uuid
from pathlib import Path

import chess
import chess.engine

BASE_DIR = Path(__file__).resolve().parent
WIN_ENGINE = BASE_DIR / "engine" / "stockfish.exe"

def _find_stockfish():
    if WIN_ENGINE.exists():
        return str(WIN_ENGINE)
    sys_stockfish = shutil.which("stockfish")
    if sys_stockfish:
        return sys_stockfish
    for p in ["/usr/games/stockfish", "/usr/bin/stockfish"]:
        if Path(p).exists():
            return p
    return str(WIN_ENGINE)

ENGINE_PATH = _find_stockfish()

OVERVIEW_TIME = 0.15   # seconds per position (overview pass)
DEEP_TIME = 2.0        # seconds per position (deep pass on click)
EVAL_TIME = 0.3        # seconds for the interactive analysis board
OVERVIEW_DEPTH = 18
DEEP_DEPTH = 24


class EngineError(Exception):
    pass


def _require_engine():
    path_obj = Path(ENGINE_PATH)
    if not path_obj.exists() and not shutil.which("stockfish"):
        raise EngineError(
            "Stockfish not found. Run setup.py first "
            "(.venv\\Scripts\\python.exe setup.py) or install stockfish on system."
        )
    return ENGINE_PATH


class EngineManager:
    """Owns one Stockfish process (thread-safe) for all analysis requests."""

    def __init__(self):
        _require_engine()
        self._lock = threading.Lock()
        self._engine = None

    def _get(self):
        if self._engine is None:
            eng = chess.engine.SimpleEngine.popen_uci(str(ENGINE_PATH))
            try:
                eng.configure({
                    "Threads": 2,
                    "Hash": 128,
                })
            except Exception:
                eng.quit()
                raise
            self._engine = eng
        return self._engine

    def analyse(self, board: chess.Board, time_limit: float, multipv: int = 3):
        """Analyse a position; returns list of {cp, mate, move, pv} sorted best-first
        for the side to move."""
        # Terminal positions: no moves to search
        if board.is_game_over():
            if board.is_checkmate():
                # Side to move is mated (White-perspective cp and mate sign)
                white_wins = board.turn == chess.BLACK
                cp = 100000 if white_wins else -100000
                return [{"cp": cp, "mate": 1 if white_wins else -1, "move": None,
                         "san": None, "pv": [], "depth": 0}]
            return [{"cp": 0, "mate": None, "move": None, "san": None,
                     "pv": [], "depth": 0}]

        with self._lock:
            engine = self._get()
            try:
                results = engine.analyse(
                    board,
                    chess.engine.Limit(time=time_limit),
                    multipv=multipv,
                )
            except Exception:
                # Engine may have died; restart once
                self.quit()
                engine = self._get()
                results = engine.analyse(
                    board,
                    chess.engine.Limit(time=time_limit),
                    multipv=multipv,
                )

        lines = []
        for res in results:
            score = res["score"].white()  # always White's perspective
            cp = score.score(mate_score=100000)
            mate_in = score.mate()
            pv = res.get("pv", [])
            # SAN needs a walking board: first move from `board`, then push
            sans = []
            pv_uci = []
            walk = board.copy()
            for m in pv[:6]:
                try:
                    sans.append(walk.san(m))
                    pv_uci.append(m.uci())
                    walk.push(m)
                except (ValueError, AssertionError):
                    break
            lines.append({
                "cp": cp,
                "mate": mate_in,
                "move": pv[0].uci() if pv else None,
                "san": sans[0] if sans else None,
                "pv": sans,
                "pv_uci": pv_uci,
                "depth": res.get("depth", 0),
            })
        # Sort best-first for the side to move (Black wants low White-cp)
        lines.sort(key=lambda l: l["cp"], reverse=(board.turn == chess.WHITE))
        return lines

    def quit(self):
        with self._lock:
            if self._engine is not None:
                try:
                    self._engine.quit()
                except Exception:
                    pass
                self._engine = None


manager = EngineManager()


# ---------------------------------------------------------------------------
# Analysis jobs (overview pass over a whole game)
# ---------------------------------------------------------------------------

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def start_overview_job(game_id: str, pgn: str, meta: dict) -> str:
    """Start (or reuse) an overview analysis job for a game. Returns job id."""
    with _jobs_lock:
        for jid, job in _jobs.items():
            if job["game_id"] == game_id and job["pgn"] == pgn and job["status"] in ("running", "done"):
                return jid

        jid = uuid.uuid4().hex[:12]
        _jobs[jid] = {
            "game_id": game_id,
            "status": "running",
            "done": 0,
            "total": 0,
            "current": "",
            "result": None,
            "error": None,
            "meta": meta,
            "pgn": pgn,
        }

    thread = threading.Thread(target=_run_overview, args=(jid,), daemon=True)
    thread.start()
    return jid


def get_job(jid: str) -> dict | None:
    with _jobs_lock:
        job = _jobs.get(jid)
        if job is None:
            return None
        # Copy without the heavy fields
        return {k: v for k, v in job.items() if k not in ("pgn", "meta")}


def get_cached_result(game_id: str) -> dict | None:
    with _jobs_lock:
        for job in _jobs.values():
            if job["game_id"] == game_id and job["status"] == "done":
                return job["result"]
    return None


def _run_overview(jid: str):
    import analysis as analysis_mod

    with _jobs_lock:
        job = _jobs[jid]
    pgn, meta = job["pgn"], job["meta"]

    try:
        parsed = analysis_mod.parse_game(pgn, meta)
        positions = parsed["positions"]  # FEN per ply (len = plies + 1)
        moves = parsed["moves"]
        n_positions = len(positions)
        job_update(jid, total=len(moves))

        # Analyse every position once (~150 ms each); move i uses the eval
        # swing between position i and i+1.
        pos_lines = []   # pos_lines[i] = engine lines for positions[i]
        for i, fen in enumerate(positions):
            board = chess.Board(fen)
            pos_lines.append(manager.analyse(board, OVERVIEW_TIME, multipv=3))
            job_update(
                jid,
                done=int((i / n_positions) * len(moves)),
                current=f"Position {i + 1}/{n_positions}",
            )

        move_rows = []
        for i, move_info in enumerate(moves):
            board = chess.Board(positions[i])
            lines = pos_lines[i]
            best_line = lines[0]
            value_before = {"cp": best_line["cp"], "mate": best_line["mate"]}
            # Value of position i+1: eval for the side to move there
            next_lines = pos_lines[i + 1] if i + 1 < n_positions else None
            if next_lines:
                nb = next_lines[0]
                value_after = {"cp": nb["cp"], "mate": nb["mate"]}
                next_best = nb
            else:
                # Game over (mate/stalemate): derive final eval
                board_after = board.copy()
                board_after.push(chess.Move.from_uci(move_info["uci"]))
                if board_after.is_checkmate():
                    value_after = {
                        "cp": analysis_mod.MATE_VALUE,
                        "mate": 1 if board.turn == chess.WHITE else -1,
                    }
                else:
                    value_after = {"cp": 0, "mate": None}
                next_best = None

            row = analysis_mod.classify_move(
                board=board,
                move_uci=move_info["uci"],
                value_before=value_before,
                value_after=value_after,
                best_line=best_line,
                lines=lines,
                next_best=next_best,
                move_index=i,
            )
            move_rows.append(row)

            job_update(
                jid,
                done=i + 1,
                current=f"{move_info['san']} ({'White' if board.turn else 'Black'})",
            )

        report = analysis_mod.build_report(parsed, move_rows)
        result = {
            "meta": parsed["meta"],
            "moves": move_rows,
            "report": report,
            "positions": positions,
        }

        analysis_mod.save_cache(game_id=job["game_id"], data=result)

        with _jobs_lock:
            _jobs[jid].update(status="done", result=result, current="")
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        with _jobs_lock:
            _jobs[jid].update(status="error", error=str(exc))


def job_update(jid: str, **fields):
    with _jobs_lock:
        if jid in _jobs:
            _jobs[jid].update(fields)


# ---------------------------------------------------------------------------
# Single-position analyses (deep click + interactive board)
# ---------------------------------------------------------------------------

def deep_analyse(fen: str) -> dict:
    """Deep analysis of one position (1-3 s). Used when the user clicks a move."""
    import analysis as analysis_mod

    board = chess.Board(fen)
    lines = manager.analyse(board, DEEP_TIME, multipv=3)
    if lines and lines[0].get("pv_uci"):
        lines[0]["pv_explanations"] = analysis_mod.explain_pv_line(
            fen, lines[0]["pv_uci"], lines[0]
        )
    return {"fen": fen, "lines": lines}


def quick_analyse(fen: str) -> dict:
    """Fast eval for the interactive analysis board (~0.3 s)."""
    board = chess.Board(fen)
    lines = manager.analyse(board, EVAL_TIME, multipv=3)
    return {"fen": fen, "lines": lines, "turn": "w" if board.turn else "b"}
