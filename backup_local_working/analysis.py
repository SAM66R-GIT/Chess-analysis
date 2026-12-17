"""Move classification, coach explanations, accuracy and the game report."""

import io
import json
import math
import re
from pathlib import Path

import chess
import chess.pgn

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
CACHE_VERSION = 3

# --- Classification thresholds (loss = centipawns lost vs best move) --------
BRILLIANT_MAX_LOSS = 20
BEST_MAX_LOSS = 10
EXCELLENT_MAX_LOSS = 30
GOOD_MAX_LOSS = 60
INACCURACY_MAX_LOSS = 150
MISTAKE_MAX_LOSS = 300
# >= MISTAKE_MAX_LOSS -> Blunder

MATE_VALUE = 100000

LABELS = {
    "brilliant": "★ Brilliant",
    "great": "★ Great",
    "best": "✓ Best",
    "excellent": "✓ Excellent",
    "good": "✓ Good",
    "book": "📖 Book",
    "inaccuracy": "△ Inaccuracy",
    "mistake": "△ Mistake",
    "blunder": "✗ Blunder",
    "missed_win": "? Missed Win",
}

MATERIAL = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

# ---------------------------------------------------------------------------
# Opening names (common lines by SAN sequence)
# ---------------------------------------------------------------------------
OPENINGS = [
    ("e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6", "Sicilian Defense, Najdorf Variation"),
    ("e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6", "Sicilian Defense, Dragon Variation"),
    ("e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3", "Sicilian Defense, Classical"),
    ("e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6", "Sicilian Defense, Kan Variation"),
    ("e4 c5 Nf3 e6", "Sicilian Defense, French Variation"),
    ("e4 c5 Nf3 d6", "Sicilian Defense, Old Sicilian"),
    ("e4 c5 Nf3 Nc6", "Sicilian Defense, Old Sicilian"),
    ("e4 c5 Nc3", "Sicilian Defense, Closed"),
    ("e4 c5 c3", "Sicilian Defense, Alapin Variation"),
    ("e4 c5 d4", "Sicilian Defense, Smith-Morra"),
    ("e4 c5", "Sicilian Defense"),
    ("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O", "Ruy Lopez, Closed"),
    ("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7", "Ruy Lopez, Closed"),
    ("e4 e5 Nf3 Nc6 Bb5", "Ruy Lopez"),
    ("e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4", "Italian Game, Giuoco Piano"),
    ("e4 e5 Nf3 Nc6 Bc4 Bc5", "Italian Game, Giuoco Piano"),
    ("e4 e5 Nf3 Nc6 Bc4", "Italian Game"),
    ("e4 e5 Nf3 Nc6 d4 exd4 Nxd4", "Scotch Game"),
    ("e4 e5 Nf3 Nc6 d4", "Scotch Game"),
    ("e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4 d4 d5", "Petrov Defense, Modern"),
    ("e4 e5 Nf3 Nf6", "Petrov Defense"),
    ("e4 e5 Nf3 Nc6 Nc3 Nf6", "Four Knights Game"),
    ("e4 e5 Nf3 Nc6", "King's Knight Opening"),
    ("e4 e5 Nf3 d6 d4", "Philidor Defense"),
    ("e4 e5 Bc4", "Bishop's Opening"),
    ("e4 e5 f4", "King's Gambit"),
    ("e4 e5 Nc3", "Vienna Game"),
    ("e4 e5 d4", "Center Game"),
    ("e4 e5", "King's Pawn Game"),
    ("e4 e6 d4 d5 Nc3 Nf6 Bg5", "French Defense, Classical"),
    ("e4 e6 d4 d5 Nc3", "French Defense, Classical"),
    ("e4 e6", "French Defense"),
    ("e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5", "Caro-Kann Defense, Classical"),
    ("e4 c6 d4 d5", "Caro-Kann Defense"),
    ("e4 c6", "Caro-Kann Defense"),
    ("e4 d5 exd5 Qxd5 Nc3", "Scandinavian Defense, Main Line"),
    ("e4 d5 exd5 Qxd5", "Scandinavian Defense"),
    ("e4 d5", "Scandinavian Defense"),
    ("e4 d6 d4 Nf6 Nc3 g6", "Pirc Defense"),
    ("e4 d6", "Pirc Defense"),
    ("e4 Nf6 d5", "Alekhine Defense, Modern"),
    ("e4 Nf6", "Alekhine Defense"),
    ("e4 g6 d4 Nf6 Nc3", "Modern Defense"),
    ("e4 g6", "Modern Defense"),
    ("e4 b6", "Owen's Defense"),
    ("e4", "King's Pawn Opening"),
    ("d4 d5 c4 e6 Nc3 Nf6", "Queen's Gambit Declined"),
    ("d4 d5 c4 e6", "Queen's Gambit Declined"),
    ("d4 d5 c4 c6", "Slav Defense"),
    ("d4 d5 c4 dxc4", "Queen's Gambit Accepted"),
    ("d4 d5 c4", "Queen's Gambit"),
    ("d4 Nf6 c4 e6 Nc3 Bb4", "Nimzo-Indian Defense"),
    ("d4 Nf6 c4 e6", "Indian Defense, King's Indian/Semi-Slav family"),
    ("d4 Nf6 c4 g6 Nc3 d6 e4", "King's Indian Defense, Classical"),
    ("d4 Nf6 c4 g6", "King's Indian Defense"),
    ("d4 Nf6 c4 Bg4", "Queen's Indian / Bogo-Indian family"),
    ("d4 Nf6 Nf3 g6", "Indian Defense, King's Indian Attack"),
    ("d4 Nf6 Nf3", "Indian Defense, Two Knights"),
    ("d4 Nf6", "Indian Defense"),
    ("d4 f5", "Dutch Defense"),
    ("d4 d5", "Closed Game"),
    ("c4 e5 Nc3 Nf6 Nf3", "English Opening, King's Knight"),
    ("c4 e5", "English Opening, King's Pawn Variation"),
    ("c4", "English Opening"),
    ("Nf3 d5 d4", "Réti Opening, Advance"),
    ("Nf3", "Réti Opening"),
    ("f4", "Bird's Opening"),
    ("b3", "Larsen's Opening"),
    ("g3", "King's Fianchetto Opening"),
    ("Nc3", "Van't Kruijs Opening"),
    ("d4", "Queen's Pawn Opening"),
]


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def parse_game(pgn: str, meta: dict | None = None) -> dict:
    """Parse PGN into positions (one per ply + start), moves and metadata."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("Could not parse the PGN of this game.")

    headers = dict(game.headers)
    board = game.board()
    positions = [board.fen()]
    moves = []

    for ply, node in enumerate(game.mainline(), start=1):
        move = node.move
        san = board.san(move)
        clock = None
        m = re.search(r"\[%clk ([^\]]+)\]", node.comment or "")
        if m:
            clock = m.group(1)
        board.push(move)
        positions.append(board.fen())
        moves.append({
            "ply": ply,
            "uci": move.uci(),
            "san": san,
            "color": "w" if ply % 2 == 1 else "b",
            "move_no": (ply + 1) // 2,
            "clock": clock,
        })

    meta = meta or {}
    meta_out = {
        "white": headers.get("White", meta.get("white", "White")),
        "black": headers.get("Black", meta.get("black", "Black")),
        "result": headers.get("Result", meta.get("result", "*")),
        "date": headers.get("Date", ""),
        "event": headers.get("Event", ""),
        "time_control": headers.get("TimeControl", ""),
        "white_rating": headers.get("WhiteElo") or meta.get("white_rating"),
        "black_rating": headers.get("BlackElo") or meta.get("black_rating"),
        "url": meta.get("url", ""),
        "id": meta.get("id", ""),
        "opening": detect_opening(moves),
    }
    return {"positions": positions, "moves": moves, "meta": meta_out,
            "headers": headers}


def detect_opening(moves: list) -> str:
    played = " ".join(m["san"] for m in moves)
    best_prefix, best_name = "", ""
    for prefix, name in OPENINGS:
        if (played == prefix or played.startswith(prefix + " ")) and len(prefix) > len(best_prefix):
            best_prefix, best_name = prefix, name
    return best_name or "Unknown Opening"


def book_ply_count(sans: list) -> int:
    """How many leading half-moves follow a known opening line (book moves).

    A move is book if the SAN sequence so far is a prefix of one of the
    OPENINGS lines (same matching logic as detect_opening).
    """
    played = " ".join(sans)
    best_prefix = ""
    for prefix, _name in OPENINGS:
        if (played == prefix or played.startswith(prefix + " ")) and len(prefix) > len(best_prefix):
            best_prefix = prefix
    return len(best_prefix.split()) if best_prefix else 0


# ---------------------------------------------------------------------------
# Evaluation helpers
# ---------------------------------------------------------------------------
def mover_value(eval_dict: dict, mover_is_white: bool) -> float:
    """Convert a White-perspective eval (cp or mate) into mover's perspective."""
    if eval_dict.get("mate") is not None:
        mate = int(eval_dict["mate"])
        white_mate = mate > 0
        value = float(MATE_VALUE - abs(mate) * 10)
        if not white_mate:
            value = -value
        return value if mover_is_white else -value
    return float(eval_dict.get("cp", 0)) * (1 if mover_is_white else -1)


def eval_to_white_cp(eval_dict: dict) -> int:
    """Eval dict -> White-perspective centipawns (mate = +-100000-ish)."""
    if eval_dict.get("mate") is not None:
        mate = int(eval_dict["mate"])
        value = MATE_VALUE - abs(mate) * 10
        return value if mate > 0 else -value
    return int(eval_dict.get("cp", 0))


def material_total(board: chess.Board, color: bool) -> int:
    return sum(MATERIAL[pt] * len(board.pieces(pt, color)) for pt in MATERIAL)


def game_phase(board: chess.Board) -> str:
    non_pawn = sum(
        len(board.pieces(pt, chess.WHITE)) + len(board.pieces(pt, chess.BLACK))
        for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
    )
    has_queen = (board.pieces(chess.QUEEN, chess.WHITE)
                 or board.pieces(chess.QUEEN, chess.BLACK))
    if not has_queen or non_pawn <= 6:
        return "Endgame"
    return "Middlegame"


# ---------------------------------------------------------------------------
# Static Exchange Evaluation (SEE) - recursive swap algorithm
# ---------------------------------------------------------------------------
def see(board: chess.Board, move: chess.Move) -> int:
    """Value gained/lost by a move in centipawns, from the mover's perspective.

    Negative = the move loses material (a hanging piece / bad capture).
    Non-captures return 0 (positional value is Stockfish's job, not ours).
    """
    if move is None or move not in board.legal_moves:
        return 0
    if not board.is_capture(move) and move.promotion is None:
        return 0

    target = move.to_square

    # Occupancy after the move
    occ = (board.occupied & ~(1 << move.from_square)) | (1 << target)
    if board.is_en_passant(move):
        cap_sq = chess.square(chess.square_file(target),
                              chess.square_rank(move.from_square))
        occ &= ~(1 << cap_sq)
        captured_value = 100
    else:
        victim = board.piece_at(target)
        captured_value = MATERIAL[victim.piece_type] * 100 if victim else 0

    # Value of the piece our move puts on the target square
    our_value = MATERIAL[board.piece_at(move.from_square).piece_type] * 100
    if move.promotion is not None:
        our_value = MATERIAL[move.promotion] * 100

    opp_gain = _see_swap(board, occ, not board.turn, our_value, target)
    result = captured_value - opp_gain
    return result


def _see_swap(board: chess.Board, occ: int, side: bool, value_on_square: int,
              target: chess.Square, depth: int = 0) -> int:
    """Gain for `side` from capturing the piece worth `value_on_square`."""
    if depth > 10:
        return 0

    # Least valuable attacker of `side` on target
    least_val, least_sq = None, None
    for pt in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK,
               chess.QUEEN, chess.KING):
        for sq in board.pieces(pt, side):
            if not (occ & (1 << sq)):
                continue
            if _attacks_square(board, sq, target, pt, occ):
                least_val = MATERIAL[pt] * 100
                least_sq = sq
                break
        if least_sq is not None:
            break

    if least_sq is None:
        return 0  # nobody can capture; the piece survives

    # Capture happens: side wins value_on_square, but its attacker (now on the
    # target square) may be recaptured by the opponent.
    new_occ = (occ & ~(1 << least_sq)) | (1 << target)
    opponent_gain = _see_swap(board, new_occ, not side, least_val,
                              target, depth + 1)
    return value_on_square - opponent_gain


def _attacks_square(board: chess.Board, frm: chess.Square, to: chess.Square,
                    pt, occ: int) -> bool:
    """Does a piece of type `pt` on frm attack to (with occupancy occ)?"""
    if frm == to:
        return False
    if pt == chess.PAWN:
        piece = board.piece_at(frm)
        if piece is None:
            return False
        dr = chess.square_rank(to) - chess.square_rank(frm)
        df = abs(chess.square_file(to) - chess.square_file(frm))
        return df == 1 and dr == (1 if piece.color == chess.WHITE else -1)
    if pt == chess.KNIGHT:
        return chess.square_distance(frm, to) == 2 and (
            chess.BB_KNIGHT_ATTACKS[frm] >> to) & 1
    if pt == chess.KING:
        return chess.square_distance(frm, to) == 1
    # sliding pieces: same line + clear path
    df = abs(chess.square_file(to) - chess.square_file(frm))
    dr = abs(chess.square_rank(to) - chess.square_rank(frm))
    if pt == chess.BISHOP:
        if df != dr:
            return False
    elif pt == chess.ROOK:
        if df != 0 and dr != 0:
            return False
    elif pt == chess.QUEEN:
        if df != 0 and dr != 0 and df != dr:
            return False
    between = chess.between(frm, to)
    if not between:
        return False
    return (between & occ) == 0


# ---------------------------------------------------------------------------
# Move classification
# ---------------------------------------------------------------------------
def classify_move(board: chess.Board, move_uci: str, value_before: dict,
                  value_after: dict, best_line: dict, lines: list,
                  next_best: dict | None, move_index: int) -> dict:
    """Classify one move and write a coach explanation.

    value_before: eval of the position BEFORE this move (White perspective)
    value_after:  eval of the position AFTER this move  (White perspective)
    best_line:    engine's best line for the position BEFORE the move
    next_best:    engine's best line for the position AFTER the move
                  (i.e. the opponent's best reply), or None
    """
    mover_is_white = board.turn == chess.WHITE
    move = chess.Move.from_uci(move_uci)
    mover_san = board.san(move)
    opponent = "Black" if mover_is_white else "White"

    prev_v = mover_value(value_before, mover_is_white)
    played_v = mover_value(value_after, mover_is_white)
    loss = max(0.0, prev_v - played_v)

    best_uci = best_line.get("move")
    is_best = best_uci == move_uci

    board_after = board.copy()
    board_after.push(move)

    # --- Detect special situations -----------------------------------------
    material_now = see(board, move)  # centipawns; negative = hangs material
    mate_score = value_after.get("mate")
    delivered_mate = board_after.is_checkmate() or (
        mate_score is not None
        and ((mover_is_white and mate_score > 0)
             or (not mover_is_white and mate_score < 0))
    )

    prev_mate = value_before.get("mate")
    mover_had_mate = prev_mate is not None and (
        (mover_is_white and prev_mate > 0) or (not mover_is_white and prev_mate < 0)
    )
    missed_mate = mover_had_mate and not delivered_mate

    mover_was_winning = prev_v >= 500
    still_winning = played_v >= 500
    missed_win = (mover_was_winning and not still_winning and loss >= 400
                  and not missed_mate)

    # --- Label --------------------------------------------------------------
    # How much every alternative to the best move loses (None = alternatives fine)
    alt_loss = (_only_move_keeps_mover(prev_v, lines, mover_is_white)
                if is_best else None)

    if delivered_mate:
        label = "best"
    elif loss <= BRILLIANT_MAX_LOSS and material_now <= -200 and is_best:
        label = "brilliant"
    elif is_best and loss <= EXCELLENT_MAX_LOSS:
        # is_best with tiny loss = engine's move (small deltas are 150ms noise)
        label = "great" if alt_loss is not None else "best"
    elif loss <= EXCELLENT_MAX_LOSS:
        label = "excellent"
    elif loss <= GOOD_MAX_LOSS:
        label = "good"
    elif loss <= INACCURACY_MAX_LOSS:
        label = "inaccuracy"
    elif loss <= MISTAKE_MAX_LOSS:
        label = "mistake"
    else:
        label = "blunder"

    if missed_win and label in ("mistake", "blunder"):
        label = "missed_win"

    # --- Explanation --------------------------------------------------------
    explanation = _explain(
        label=label, loss=loss, board=board, board_after=board_after,
        mover_is_white=mover_is_white, mover_san=mover_san, move=move,
        best_line=best_line, next_best=next_best, material_now=material_now,
        delivered_mate=delivered_mate, missed_mate=missed_mate,
        mover_was_winning=mover_was_winning, opponent=opponent,
        value_before=value_before, value_after=value_after,
        alt_loss=alt_loss,
    )

    # --- Phase -------------------------------------------------------------
    phase = "Opening" if move_index < 12 else game_phase(board)

    eval_cp = eval_to_white_cp(value_after)

    return {
        "ply": move_index + 1,
        "move_no": (move_index + 2) // 2,
        "san": mover_san,
        "uci": move_uci,
        "color": "w" if mover_is_white else "b",
        "label": label,
        "label_text": LABELS[label],
        "loss": round(loss),
        "explanation": explanation,
        "best_san": best_line.get("san"),
        "best_uci": best_uci,
        "is_best": is_best,
        "eval_after": eval_cp,
        "eval_mate": value_after.get("mate"),
        "phase": phase,
        "fen_before": board.fen(),
        "lines": [
            {"san": l.get("san"), "uci": l.get("move"), "cp": l["cp"],
             "mate": l["mate"], "pv": l.get("pv", [])}
            for l in lines[:3]
        ],
    }


def _only_move_keeps_mover(prev_v: float, lines: list, mover_is_white: bool):
    """If every alternative to the best move loses >= 300cp for the mover,
    return that minimum loss (the 'Great' case); otherwise None."""
    if len(lines) < 2:
        return None
    min_alt = None
    for alt in lines[1:]:
        alt_v = mover_value({"cp": alt["cp"], "mate": alt["mate"]}, mover_is_white)
        alt_loss = max(0.0, prev_v - alt_v)
        min_alt = alt_loss if min_alt is None else min(min_alt, alt_loss)
    if min_alt is not None and min_alt >= 300:
        return min_alt
    return None


PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}


def _newly_attacked_targets(board: chess.Board, move: chess.Move) -> list[tuple[int, chess.Square]]:
    """Return opponent pieces (>= knight, or undefended pawn) newly attacked after `move`."""
    mover_color = board.turn
    opp_color = not mover_color
    after = board.copy()
    after.push(move)
    targets = []
    attacker = after.piece_at(move.to_square)
    if not attacker:
        return targets
    for sq in after.attacks(move.to_square):
        victim = after.piece_at(sq)
        if not victim or victim.color != opp_color or victim.piece_type == chess.KING:
            continue
        undefended = not after.is_attacked_by(opp_color, sq)
        higher_val = MATERIAL[victim.piece_type] > MATERIAL[attacker.piece_type]
        if (victim.piece_type != chess.PAWN and (undefended or higher_val)) or (
            victim.piece_type == chess.PAWN and undefended
        ):
            targets.append((victim.piece_type, sq))
    targets.sort(key=lambda t: MATERIAL[t[0]], reverse=True)
    return targets


def _describe_why_bad(
    board: chess.Board,
    board_after: chess.Board,
    move: chess.Move,
    best_move: chess.Move | None,
    best_san: str,
    reply_move: chess.Move | None,
    material_now: int,
    opponent: str,
) -> list[str]:
    """Return concise, board-verified reasons why the played move was bad."""
    reasons: list[str] = []
    mover_color = board.turn
    opp_color = not mover_color
    moved_piece = board.piece_at(move.from_square)
    moved_name = PIECE_NAMES[moved_piece.piece_type] if moved_piece else "piece"

    # 1. Played move itself loses material or steps into danger
    if material_now <= -200:
        pawns = abs(material_now) / 100
        if board.is_capture(move):
            reasons.append(f"this capture loses about {pawns:.0f} pawns of material")
        else:
            reasons.append(
                f"it moves your {moved_name} onto an attacked square ({chess.square_name(move.to_square)}) and loses about {pawns:.0f} pawns of material"
            )
    elif material_now < 0:
        reasons.append(f"it loses material on {chess.square_name(move.to_square)}")

    # 2. Abandoned a defender or left a target hanging for the opponent's reply
    if reply_move is not None and board_after.is_capture(reply_move):
        cap_sq = reply_move.to_square
        victim = board_after.piece_at(cap_sq)
        if victim and victim.color == mover_color:
            v_name = PIECE_NAMES[victim.piece_type]
            sq_name = chess.square_name(cap_sq)
            was_defended_by_moved = cap_sq in board.attacks(move.from_square)
            now_undefended = not board_after.is_attacked_by(mover_color, cap_sq)
            if was_defended_by_moved and now_undefended:
                reasons.append(f"moving the {moved_name} leaves your {v_name} on {sq_name} undefended")
            elif now_undefended and cap_sq != move.to_square:
                reasons.append(f"it leaves your {v_name} on {sq_name} undefended")

    # 3. Missed a stronger tactical or positional opportunity
    if best_move is not None and best_move != move:
        if board.is_capture(best_move):
            vic = board.piece_at(best_move.to_square)
            vic_name = PIECE_NAMES[vic.piece_type] if vic else "pawn"
            played_cap_val = 0
            if board.is_capture(move):
                pv_piece = board.piece_at(move.to_square)
                played_cap_val = MATERIAL[pv_piece.piece_type] if pv_piece else 1
            if not board.is_capture(move) or (vic and MATERIAL[vic.piece_type] > played_cap_val):
                best_see = see(board, best_move)
                verb = "win" if best_see >= 200 else "capture"
                reasons.append(
                    f"it misses a chance to {verb} {opponent}'s {vic_name} with {best_san}"
                )
        elif board.gives_check(best_move) and not board.gives_check(move):
            reasons.append(f"it misses a strong check with {best_san}")
        elif board.is_castling(best_move) and not board.is_castling(move):
            reasons.append(f"it delays getting your king to safety with {best_san}")
        else:
            best_targets = _newly_attacked_targets(board, best_move)
            if best_targets and not reasons:
                pt, tsq = best_targets[0]
                reasons.append(
                    f"it misses {best_san}, which attacks {opponent}'s {PIECE_NAMES[pt]} on {chess.square_name(tsq)}"
                )
            elif (
                not reasons
                and board.fullmove_number <= 12
                and not board.is_capture(move)
            ):
                bp = board.piece_at(best_move.from_square)
                home_rank = 0 if mover_color == chess.WHITE else 7
                if bp and bp.piece_type in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(best_move.from_square) == home_rank:
                    reasons.append(
                        f"it misses developing your {PIECE_NAMES[bp.piece_type]} with {best_san}"
                    )

    if (
        not reasons
        and board.has_castling_rights(mover_color)
        and not board_after.has_castling_rights(mover_color)
        and not board.is_castling(move)
    ):
        reasons.append("it gives up the right to castle")

    return reasons


def _describe_reply_threat(
    board_after: chess.Board, reply_move: chess.Move, reply_san: str, opponent: str
) -> str:
    """Describe what the opponent's best reply captures, attacks, develops, or threatens."""
    mover_color = not board_after.turn
    attacker = board_after.piece_at(reply_move.from_square)
    att_name = PIECE_NAMES[attacker.piece_type] if attacker else "piece"
    gives_check = board_after.gives_check(reply_move)
    targets = _newly_attacked_targets(board_after, reply_move)

    if board_after.is_capture(reply_move):
        if board_after.is_en_passant(reply_move):
            v_name = "pawn"
        else:
            vic = board_after.piece_at(reply_move.to_square)
            v_name = PIECE_NAMES[vic.piece_type] if vic else "piece"
        sq_name = chess.square_name(reply_move.to_square)
        undef = not board_after.is_attacked_by(mover_color, reply_move.to_square)
        cap_see = see(board_after, reply_move)
        if undef or cap_see >= 200:
            desc = f"{opponent} can capture your free {v_name} on {sq_name} with {reply_san}"
        else:
            desc = f"{opponent} can capture your {v_name} on {sq_name} with {reply_san}"
        if gives_check:
            desc += " with check"
        elif targets:
            pt, tsq = targets[0]
            desc += f", also attacking your {PIECE_NAMES[pt]} on {chess.square_name(tsq)}"
        return desc

    # Non-capture checks and forks
    if gives_check:
        non_pawn = [(pt, sq) for pt, sq in targets if pt != chess.PAWN]
        if non_pawn:
            pt, tsq = non_pawn[0]
            return (
                f"{opponent} can play {reply_san}, giving check and forking your king and "
                f"{PIECE_NAMES[pt]} on {chess.square_name(tsq)}"
            )
        return f"{opponent} can give check with {reply_san}"

    non_pawn = [(pt, sq) for pt, sq in targets if pt != chess.PAWN]
    if len(non_pawn) >= 2:
        t1, s1 = non_pawn[0]
        t2, s2 = non_pawn[1]
        return (
            f"{opponent} can play {reply_san}, forking your {PIECE_NAMES[t1]} on {chess.square_name(s1)} "
            f"and {PIECE_NAMES[t2]} on {chess.square_name(s2)}"
        )
    if targets:
        pt, tsq = targets[0]
        return (
            f"{opponent} can play {reply_san}, attacking your {PIECE_NAMES[pt]} on {chess.square_name(tsq)}"
        )
    if board_after.is_castling(reply_move):
        return f"{opponent} can castle to safety with {reply_san}"
    if reply_move.promotion is not None:
        return f"{opponent} can promote a pawn with {reply_san}"

    home_rank = 0 if board_after.turn == chess.WHITE else 7
    if (
        attacker
        and attacker.piece_type in (chess.KNIGHT, chess.BISHOP)
        and chess.square_rank(reply_move.from_square) == home_rank
        and board_after.fullmove_number <= 14
    ):
        return f"{opponent} can develop their {att_name} to an active square with {reply_san}"

    return f"{opponent} can respond with {reply_san}"


def _join_clauses(items: list[str]) -> str:
    if len(items) <= 1:
        return items[0] if items else ""
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def explain_pv_line(fen: str, pv_uci: list[str], line_eval: dict | None = None) -> list[str]:
    """Generate board-verified coach explanations for each move in an engine PV."""
    board = chess.Board(fen)
    explanations: list[str] = []

    for idx, uci in enumerate(pv_uci[:4]):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break

        san = board.san(move)
        mover_color = board.turn
        opp_color = not mover_color
        mover = "White" if mover_color == chess.WHITE else "Black"
        opponent = "Black" if mover_color == chess.WHITE else "White"
        piece = board.piece_at(move.from_square)
        piece_name = PIECE_NAMES[piece.piece_type] if piece else "piece"

        after = board.copy()
        after.push(move)

        if after.is_checkmate():
            explanations.append(f"Checkmate! {san} ends the game immediately.")
            board = after
            continue

        reasons: list[str] = []

        if board.is_capture(move):
            if board.is_en_passant(move):
                v_name = "pawn"
            else:
                vic = board.piece_at(move.to_square)
                v_name = PIECE_NAMES[vic.piece_type] if vic else "piece"
            sq_name = chess.square_name(move.to_square)
            best_see = see(board, move)
            undef = not board.is_attacked_by(opp_color, move.to_square)
            verb = "wins" if (undef or best_see >= 100) else "captures"
            reasons.append(f"{verb} {opponent}'s {v_name} on {sq_name}")

        targets = _newly_attacked_targets(board, move)
        if board.gives_check(move):
            non_pawn = [(pt, sq) for pt, sq in targets if pt != chess.PAWN]
            if non_pawn:
                pt, tsq = non_pawn[0]
                reasons.append(
                    f"gives check and forks the king and {opponent}'s {PIECE_NAMES[pt]} on {chess.square_name(tsq)}"
                )
            else:
                reasons.append("gives check")
        elif targets:
            non_pawn = [(pt, sq) for pt, sq in targets if pt != chess.PAWN]
            if len(non_pawn) >= 2:
                t1, s1 = non_pawn[0]
                t2, s2 = non_pawn[1]
                reasons.append(
                    f"forks {opponent}'s {PIECE_NAMES[t1]} on {chess.square_name(s1)} and {PIECE_NAMES[t2]} on {chess.square_name(s2)}"
                )
            else:
                pt, tsq = targets[0]
                reasons.append(f"attacks {opponent}'s {PIECE_NAMES[pt]} on {chess.square_name(tsq)}")

        if board.is_castling(move):
            reasons.append("castles to get the king to safety and activate the rook")
        elif move.promotion is not None:
            reasons.append(f"promotes the pawn to a {PIECE_NAMES[move.promotion]}")

        # Check if this move defends an attacked friendly piece or pawn
        defended_msgs: list[str] = []
        old_attacks = board.attacks(move.from_square)
        new_attacks = after.attacks(move.to_square)
        for sq in new_attacks:
            if sq in old_attacks:
                continue
            ally = after.piece_at(sq)
            if not ally or ally.color != mover_color or ally.piece_type == chess.KING:
                continue
            if board.is_attacked_by(opp_color, sq):
                defended_msgs.append((MATERIAL[ally.piece_type], f"defends the {PIECE_NAMES[ally.piece_type]} on {chess.square_name(sq)}"))
        if defended_msgs:
            defended_msgs.sort(key=lambda x: x[0], reverse=True)
            reasons.append(defended_msgs[0][1])

        home_rank = 0 if mover_color == chess.WHITE else 7
        if (
            piece
            and piece.piece_type in (chess.KNIGHT, chess.BISHOP)
            and chess.square_rank(move.from_square) == home_rank
            and board.fullmove_number <= 14
        ):
            reasons.insert(0, f"develops the {piece_name} toward the center")
        elif not reasons:
            if piece and piece.piece_type == chess.PAWN and chess.square_file(move.to_square) in (2, 3, 4):
                reasons.append("strengthens the center and opens lines for the pieces")
            elif piece and piece.piece_type in (chess.ROOK, chess.QUEEN):
                reasons.append(f"activates the {piece_name} to a stronger square")
            else:
                reasons.append("improves piece coordination and keeps the position solid")

        body = _join_clauses(reasons[:3])
        if idx == 0:
            text = f"{san} is the best move — {body}."
            if line_eval is not None:
                text += f" Keeps the eval around {_fmt_eval(line_eval)}."
        elif idx == 1:
            text = f"{mover} is expected to reply with {san} — {body}."
        else:
            text = f"{mover} follows up with {san} — {body}."

        explanations.append(text)
        board = after

    return explanations


def _describe_move(board: chess.Board, move: chess.Move, san: str) -> str:
    parts = []
    if board.is_capture(move):
        parts.append("wins material")
    if board.gives_check(move):
        parts.append("gives check")
    if board.is_castling(move):
        parts.append("gets the king to safety")
    piece = board.piece_at(move.from_square)
    if piece and piece.piece_type == chess.PAWN and chess.square_rank(move.to_square) in (0, 7):
        parts.append("promotes")
    if not parts:
        if piece and piece.piece_type in (chess.KNIGHT, chess.BISHOP) and board.fullmove_number <= 10:
            parts.append("develops a piece toward the center")
        elif piece and piece.piece_type == chess.PAWN:
            parts.append("controls the center")
        else:
            parts.append("keeps the position solid")
    return " and ".join(parts)


def _explain(label: str, loss: float, board: chess.Board, board_after: chess.Board,
             mover_is_white: bool, mover_san: str, move: chess.Move,
             best_line: dict, next_best: dict | None, material_now: int,
             delivered_mate: bool, missed_mate: bool, mover_was_winning: bool,
             opponent: str, value_before: dict, value_after: dict,
             alt_loss: float | None = None) -> str:
    best_san = best_line.get("san", "?")
    best_uci = best_line.get("move")
    best_move = chess.Move.from_uci(best_uci) if best_uci else None
    loss_pawns = loss / 100.0
    reply_san = next_best.get("san") if next_best else None
    reply_uci = next_best.get("move") if next_best else None
    reply_move = chess.Move.from_uci(reply_uci) if reply_uci else None
    # 150ms search noise can make the engine's own move show a tiny loss;
    # never claim it "prefers" a different move when that move was played.
    prefers_other = best_san and best_san != mover_san

    if delivered_mate:
        return f"Checkmate! {mover_san} ends the game — the strongest move available."
    if missed_mate:
        mate_in = abs(value_before.get("mate") or 0)
        return (f"Missed a forced checkmate in {mate_in}. "
                f"{best_san} would have finished the game immediately.")

    if label == "brilliant":
        return (f"{mover_san} is brilliant! It sacrifices material on purpose — "
                f"the engine proves it's the strongest move in the position.")
    if label == "great":
        alt_pawns = (alt_loss or loss) / 100.0
        return (f"{mover_san} is the only move that works here. "
                f"Every alternative loses at least {alt_pawns:.1f} pawns of advantage.")
    if label == "best":
        try:
            reason = _describe_move(board, move, mover_san)
        except Exception:
            reason = "it is the engine's first choice"
        return f"{mover_san} is exactly what the engine would play — {reason}."
    if label in ("excellent", "good"):
        if not prefers_other:
            # Engine's own move (or identical eval) - 150ms noise only
            return f"{mover_san} matches the engine's first choice — a perfectly fine move."
        if loss < 5:
            return f"{mover_san} is practically as good as the best move ({best_san})."
        return (f"{mover_san} is a reasonable move. The engine slightly prefers "
                f"{best_san}, but the difference is small.")

    # Inaccuracy / mistake / blunder / missed win
    label_word = {
        "inaccuracy": "an inaccuracy",
        "mistake": "a mistake",
        "blunder": "a blunder",
        "missed_win": "a missed win",
    }.get(label, "not the best choice")

    reasons = _describe_why_bad(
        board=board,
        board_after=board_after,
        move=move,
        best_move=best_move,
        best_san=best_san,
        reply_move=reply_move,
        material_now=material_now,
        opponent=opponent,
    )

    if reasons:
        first_part = f"{mover_san} is {label_word} because " + " and ".join(reasons[:2]) + "."
    else:
        first_part = f"{mover_san} is {label_word}."

    parts = [first_part]
    if reply_move and reply_san:
        parts.append(_describe_reply_threat(board_after, reply_move, reply_san, opponent) + ".")

    if prefers_other:
        parts.append(
            f"The engine prefers {best_san}, keeping the eval around {_fmt_eval(best_line)}."
        )
    elif not reasons:
        parts.append(f"The eval swings by {loss_pawns:.1f} pawns after this move.")

    return " ".join(parts)


def _fmt_eval(line: dict) -> str:
    if line.get("mate") is not None:
        m = int(line["mate"])
        return "mate" if m == 0 else f"mate in {abs(m)}"
    cp = line.get("cp", 0)
    if abs(cp) < 50:
        return "an equal position"
    pawns = abs(cp) / 100.0
    who = "White" if cp >= 0 else "Black"
    return f"{who} +{pawns:.1f}"


# ---------------------------------------------------------------------------
# Accuracy & report
# ---------------------------------------------------------------------------
def move_accuracy(loss: float) -> float:
    """chess.com-style accuracy: 100 at 0 loss, decays with eval loss."""
    if loss <= 0:
        return 100.0
    # 100cp loss -> ~66, 300cp -> ~28, 500cp -> ~11
    return max(0.0, 100.0 * math.exp(-0.0042 * loss))


def build_report(parsed: dict, move_rows: list) -> dict:
    # Opening book: leading moves that follow a known line get the "book" label
    # (but never mask a real blunder/mistake/brilliant).
    book_plies = book_ply_count([m["san"] for m in move_rows])
    for i, r in enumerate(move_rows):
        if i < book_plies and r["label"] not in (
            "blunder", "mistake", "missed_win", "brilliant", "great"
        ):
            r["label"] = "book"
            r["label_text"] = LABELS["book"]

    white_rows = [m for m in move_rows if m["color"] == "w"]
    black_rows = [m for m in move_rows if m["color"] == "b"]

    def accuracy(rows):
        if not rows:
            return 100.0
        scores = [move_accuracy(r["loss"]) for r in rows]
        return round(sum(scores) / len(scores), 1)

    def counts(rows):
        c = {}
        for r in rows:
            c[r["label"]] = c.get(r["label"], 0) + 1
        return c

    graph = []
    for r in move_rows:
        cp = r["eval_after"]
        graph.append({
            "ply": r["ply"],
            "san": r["san"],
            "color": r["color"],
            "cp": max(-800, min(800, cp)),
            "raw_cp": cp,
            "mate": r["eval_mate"],
            "label": r["label"],
        })

    key_moments = [
        {"ply": r["ply"], "san": r["san"], "color": r["color"],
         "label": r["label"], "label_text": r["label_text"],
         "explanation": r["explanation"], "loss": r["loss"]}
        for r in move_rows
        if r["label"] in ("blunder", "mistake", "missed_win", "brilliant", "great")
    ]

    meta = parsed["meta"]
    return {
        "white": meta["white"],
        "black": meta["black"],
        "result": meta["result"],
        "opening": meta["opening"],
        "date": meta["date"],
        "time_control": meta["time_control"],
        "white_rating": meta["white_rating"],
        "black_rating": meta["black_rating"],
        "url": meta["url"],
        "accuracy_white": accuracy(white_rows),
        "accuracy_black": accuracy(black_rows),
        "counts_white": counts(white_rows),
        "counts_black": counts(black_rows),
        "graph": graph,
        "key_moments": key_moments,
        "total_moves": len(move_rows),
    }


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def cache_path(game_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "", str(game_id))[:64]
    return CACHE_DIR / f"{safe}.json"


def save_cache(game_id: str, data: dict):
    CACHE_DIR.mkdir(exist_ok=True)
    payload = dict(data)
    payload["version"] = CACHE_VERSION
    cache_path(game_id).write_text(json.dumps(payload), encoding="utf-8")


def load_cache(game_id: str) -> dict | None:
    path = cache_path(game_id)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("version") != CACHE_VERSION:
                return None
            return data
        except (json.JSONDecodeError, OSError):
            return None
    return None
