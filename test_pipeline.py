"""End-to-end pipeline test: classify a real game and print a summary."""

import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import analysis
import engine

PGN = """
[White "Kasparov"]
[Black "Topalov"]
[Result "1-0"]

1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Be3 Bg7 5. Qd2 c6 6. f3 b5 7. Nge2 Nbd7
8. Bh6 Bxh6 9. Qxh6 Bb7 10. a3 e5 11. O-O-O Qe7 12. Kb1 a6 13. Nc1 O-O-O
14. Nb3 exd4 15. Rxd4 c5 16. Rd1 Nb6 17. g3 Kb8 18. Na5 Ba8 19. Bh3 d5
20. Qf4+ Ka7 21. Rhe1 d4 22. Nd5 Nbxd5 23. exd5 Qd6 24. Rxd4 cxd4 25. Re7+ Kb6
26. Qxd4+ Kxa5 27. b4+ Ka4 28. Qc3 Qxd5 29. Ra7 Bb7 30. Rxb7 Qc4 31. Qxf6 Kxa3
32. Qxa6+ Kxb4 33. c3+ Kxc3 34. Qa1+ Kd2 35. Qb2+ Kd1 36. Bf1 Rd2 37. Rd7 Rxd7
38. Bxc4 bxc4 39. Qxh8 Rd3 40. Qa8 c3 41. Qa4+ Ke1 42. f4 f5 43. Kc1 Rd2 44. Qa7 1-0
"""


def main():
    t0 = time.time()
    parsed = analysis.parse_game(PGN, {"white": "Kasparov", "black": "Topalov"})
    print(f"parsed {len(parsed['moves'])} moves, opening: {parsed['meta']['opening']}")

    jid = engine.start_overview_job("testgame1", PGN, {"id": "testgame1"})
    while True:
        job = engine.get_job(jid)
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.5)
    print(f"status: {job['status']}  elapsed: {round(time.time() - t0, 1)}s")
    if job["status"] == "error":
        print("ERROR:", job["error"])
        raise SystemExit(1)

    result = job["result"]
    rep = result["report"]
    print("Accuracy W/B:", rep["accuracy_white"], "/", rep["accuracy_black"])
    print("Opening:", rep["opening"])
    print("Counts W:", rep["counts_white"])
    print("Counts B:", rep["counts_black"])
    print("Key moments:", len(rep["key_moments"]))
    for m in rep["key_moments"][:6]:
        print("  ", m["ply"], m["san"], m["label_text"], "|", m["explanation"][:110])
    print("--- first 8 moves ---")
    for row in result["moves"][:8]:
        print("  ", row["ply"], row["san"], row["label_text"],
              "loss=", row["loss"], "|", row["explanation"][:100])
    print("--- last move ---")
    row = result["moves"][-1]
    print("  ", row["ply"], row["san"], row["label_text"],
          "loss=", row["loss"], "|", row["explanation"][:120])


if __name__ == "__main__":
    main()
