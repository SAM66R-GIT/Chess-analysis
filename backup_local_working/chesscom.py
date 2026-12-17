"""Fetch a chess.com game from a pasted URL or game ID and return PGN + metadata.

Live games have no single-game public API endpoint, so we:
  1. read the game headers from chess.com's callback endpoint
  2. look the game up in the player's monthly PGN archive (full PGN)
Daily games use the documented /pub/daily/{id} endpoint directly.
"""

import io
import re
import time

import chess
import chess.pgn
import requests

HEADERS = {
    "User-Agent": "ChessReview/1.0 (local game review)",
    "Accept": "application/json",
}

TCN_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!?{~}(^)[_]@#$"
TCN_PROMO_PIECES = "qnrb"

# Matches: chess.com/game/live/123, chess.com/live/game/123,
# chess.com/analysis/game/live/123, chess.com/online/live/123, or bare ID
URL_RE = re.compile(
    r"chess\.com/(?:analysis/)?(?:(?:game|online)/(live|daily)|(live|daily)/game|game)/(\d{6,15})"
    r"|^\s*(\d{6,15})\s*$",
    re.IGNORECASE,
)


class ImportError_(Exception):
    """Raised when a game cannot be imported; message is user-facing."""


def parse_game_ref(text: str) -> tuple[str, str]:
    """Return (game_type, game_id) from a URL or bare ID.

    game_type is 'live' or 'daily'. Bare IDs default to 'live'.
    """
    text = (text or "").strip()
    if not text:
        raise ImportError_("Please paste a chess.com game link first.")

    m = URL_RE.search(text)
    if not m:
        raise ImportError_(
            "That doesn't look like a chess.com game link.\n"
            "Example: https://www.chess.com/game/live/1234567890"
        )
    game_type = (m.group(1) or m.group(2) or "live").lower()
    game_id = m.group(3) or m.group(4)
    return game_type, game_id


def _get_json(url: str, extra_headers: dict | None = None) -> dict:
    headers = dict(HEADERS)
    if extra_headers:
        headers.update(extra_headers)

    last_status = None
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=headers, timeout=30)
        except requests.RequestException as exc:
            raise ImportError_(f"Could not reach chess.com: {exc}") from exc
        if resp.status_code == 200:
            try:
                return resp.json()
            except ValueError as exc:
                raise ImportError_("chess.com returned an unreadable response.") from exc
        last_status = resp.status_code
        if resp.status_code in (429, 503):
            time.sleep(2 * (attempt + 1))  # transient rate-limit
            continue
        if resp.status_code == 403 and attempt == 0:
            time.sleep(1)
            continue
        break

    if last_status == 404:
        raise ImportError_(
            "Game not found on chess.com. Check that the link is correct "
            "and the game is not private."
        )
    raise ImportError_(f"chess.com returned an error (HTTP {last_status}).")


def fetch_game(url_or_id: str) -> dict:
    """Fetch a game and return {pgn, white, black, result, url, game_type, id}."""
    game_type, game_id = parse_game_ref(url_or_id)

    if game_type == "daily":
        result = _fetch_daily(game_id)
        if result:
            return result
        # No PGN yet - try the live-game lookup path below

    return _fetch_live(game_id)


def _fetch_daily(game_id: str) -> dict | None:
    """Daily game via the documented endpoint; None if no PGN available yet."""
    try:
        data = _get_json(f"https://api.chess.com/pub/daily/{game_id}")
    except ImportError_:
        return None
    pgn = (data.get("pgn") or "").strip()
    if not pgn:
        return None
    white = data.get("white", {}) or {}
    black = data.get("black", {}) or {}
    return {
        "pgn": pgn,
        "white": white.get("username", "White"),
        "black": black.get("username", "Black"),
        "white_rating": white.get("rating"),
        "black_rating": black.get("rating"),
        "result": data.get("result") or _result_from_pgn(pgn),
        "url": data.get("url", ""),
        "game_type": "daily",
        "id": game_id,
    }


def _fetch_live(game_id: str) -> dict:
    """Live game: callback endpoint for headers/TCN, archive endpoint for full PGN."""
    cb_headers = {"Referer": f"https://www.chess.com/live/game/{game_id}"}
    try:
        cb = _get_json(
            f"https://www.chess.com/callback/live/game/{game_id}", cb_headers
        )
    except ImportError_ as exc:
        # Might be a daily id pasted without /daily/ - try daily once
        daily = _fetch_daily(game_id)
        if daily:
            return daily
        raise exc from None

    game = cb.get("game", {}) or {}
    pgn_headers = game.get("pgnHeaders", {}) or {}
    white = pgn_headers.get("White", "")
    black = pgn_headers.get("Black", "")
    date_hint = pgn_headers.get("Date", "")

    # Search the players' monthly archives (exact month first, then recent months)
    pgn = ""
    last_archive_err: ImportError_ | None = None
    for username in (white, black):
        if not username:
            continue
        try:
            pgn = _find_in_archives(username, game_id, date_hint=date_hint)
        except ImportError_ as exc:
            last_archive_err = exc
            continue
        if pgn:
            break

    # Fallback: reconstruct PGN from the callback's TCN moveList (e.g. if archive
    # hasn't indexed a just-finished game yet or the archive API errored).
    if not pgn and game.get("isFinished", True):
        pgn = _pgn_from_callback(game, pgn_headers)

    if not pgn:
        if game.get("isFinished") is False:
            raise ImportError_(
                "This game is still being played on chess.com.\n"
                "Finish the game and try again."
            )
        if last_archive_err is not None:
            raise last_archive_err
        raise ImportError_(
            "The game exists on chess.com, but its PGN isn't available yet.\n"
            "Try again in a moment."
        )

    return {
        "pgn": pgn,
        "white": white or "White",
        "black": black or "Black",
        "white_rating": pgn_headers.get("WhiteElo"),
        "black_rating": pgn_headers.get("BlackElo"),
        "result": pgn_headers.get("Result") or _result_from_pgn(pgn),
        "url": f"https://www.chess.com/game/live/{game_id}",
        "game_type": "live",
        "id": game_id,
    }


def _url_has_game_id(url: str, game_id: str) -> bool:
    clean = (url or "").split("?", 1)[0].rstrip("/")
    return clean.rsplit("/", 1)[-1] == game_id


def _search_archive_url(archive_url: str, game_id: str) -> str:
    games = _get_json(archive_url).get("games", [])
    for g in games:
        if _url_has_game_id(g.get("url") or "", game_id):
            pgn = (g.get("pgn") or "").strip()
            if pgn:
                return pgn
    return ""


def _find_in_archives(
    username: str, game_id: str, date_hint: str = "", months_back: int = 4
) -> str:
    """Find a game's PGN in the player's monthly archives (date hint first)."""
    user = username.strip().lower()
    checked_url = None
    last_err: ImportError_ | None = None

    m = re.match(r"^(\d{4})\.(\d{2})\.\d{2}$", str(date_hint).strip())
    if m:
        checked_url = f"https://api.chess.com/pub/player/{user}/games/{m.group(1)}/{m.group(2)}"
        try:
            pgn = _search_archive_url(checked_url, game_id)
            if pgn:
                return pgn
        except ImportError_ as exc:
            last_err = exc

    try:
        data = _get_json(f"https://api.chess.com/pub/player/{user}/games/archives")
    except ImportError_ as exc:
        if last_err is not None:
            raise last_err
        raise exc from None

    archives = data.get("archives", [])[-months_back:]
    for archive_url in reversed(archives):
        if checked_url and archive_url.rstrip("/") == checked_url.rstrip("/"):
            continue
        try:
            pgn = _search_archive_url(archive_url, game_id)
            if pgn:
                return pgn
        except ImportError_ as exc:
            last_err = exc
            continue
        time.sleep(0.3)  # be polite to the API

    if last_err is not None:
        raise last_err
    return ""


def _decode_tcn_moves(move_list: str, start_fen: str | None = None) -> list[chess.Move]:
    """Decode Chess.com's 2-char-per-move TCN string into legal python-chess Moves."""
    if not move_list or len(move_list) % 2 != 0:
        return []
    board = chess.Board(start_fen) if start_fen else chess.Board()
    moves: list[chess.Move] = []
    for i in range(0, len(move_list), 2):
        s1 = TCN_CHARS.find(move_list[i])
        s2 = TCN_CHARS.find(move_list[i + 1])
        if s1 < 0 or s1 >= 64 or s2 < 0:
            return []
        from_sq = s1
        promotion = None
        if s2 >= 64:
            offset = s2 - 64
            promo_idx = offset // 3
            if promo_idx >= len(TCN_PROMO_PIECES):
                return []
            promotion = chess.Piece.from_symbol(TCN_PROMO_PIECES[promo_idx]).piece_type
            df = (offset % 3) - 1
            to_rank = 7 if chess.square_rank(from_sq) == 6 else 0
            to_file = chess.square_file(from_sq) + df
            if not (0 <= to_file <= 7):
                return []
            to_sq = chess.square(to_file, to_rank)
        else:
            to_sq = s2

        mv = chess.Move(from_sq, to_sq, promotion=promotion)
        if mv not in board.legal_moves:
            return []
        board.push(mv)
        moves.append(mv)
    return moves


def _pgn_from_callback(game: dict, pgn_headers: dict) -> str:
    """Reconstruct a PGN from the callback's TCN moveList and headers."""
    move_list = (game.get("moveList") or "").strip()
    if not move_list:
        return ""
    start_fen = (pgn_headers.get("FEN") or game.get("initialSetup") or "").strip() or None
    try:
        moves = _decode_tcn_moves(move_list, start_fen=start_fen)
    except ValueError:
        return ""
    if not moves:
        return ""

    pgn_game = chess.pgn.Game()
    if start_fen and start_fen != chess.STARTING_FEN:
        pgn_game.setup(chess.Board(start_fen))
    for k, v in pgn_headers.items():
        if v is not None and v != "":
            pgn_game.headers[k] = str(v)

    node = pgn_game
    for mv in moves:
        node = node.add_variation(mv)

    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=False)
    return pgn_game.accept(exporter).strip()


def _result_from_pgn(pgn: str) -> str:
    m = re.search(r'\[Result\s+"([^"]+)"\]', pgn)
    return m.group(1) if m else "*"
