"""One-time setup: installs dependencies into .venv and downloads Stockfish.

Run:  .venv\\Scripts\\python.exe setup.py
"""

import os
import re
import sys
import zipfile
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent
ENGINE_DIR = BASE_DIR / "engine"
ENGINE_EXE = ENGINE_DIR / "stockfish.exe"
RELEASES_API = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"
HEADERS = {"User-Agent": "chess-review-setup"}


def find_stockfish_asset(assets):
    """Prefer windows x64 BMI2, then generic windows x64, then any windows zip."""
    zips = [a for a in assets if a["name"].lower().endswith(".zip")]
    # x86-64 (Intel/AMD) first; never grab the ARM64 build on a normal PC
    for preferred in ("windows-x86-64", "windows-x64", "windows"):
        for a in zips:
            name = a["name"].lower()
            if preferred in name and "arm64" not in name:
                return a
    return None


def extract_engine(zip_path: Path):
    """Extract stockfish.exe from the zip into engine/."""
    with zipfile.ZipFile(zip_path) as zf:
        candidates = [
            n for n in zf.namelist()
            if n.lower().endswith(".exe")
            and "stockfish" in n.lower()
            and not n.startswith("__MACOSX")
        ]
        if not candidates:
            raise RuntimeError("No stockfish.exe found inside the downloaded zip.")
        # Prefer the shortest path (top-level binary over nested builds)
        candidates.sort(key=len)
        member = candidates[0]
        target = ENGINE_DIR / "stockfish.exe"
        with zf.open(member) as src, open(target, "wb") as dst:
            dst.write(src.read())
        return target


def download_stockfish() -> Path:
    print("[..] Querying GitHub for the latest Stockfish release...")
    resp = requests.get(RELEASES_API, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    release = resp.json()
    asset = find_stockfish_asset(release.get("assets", []))
    if asset is None:
        raise RuntimeError("No Windows Stockfish zip found in the latest release.")

    print(f"[..] Downloading {asset['name']}...")
    zip_path = BASE_DIR / asset["name"]
    with requests.get(asset["browser_download_url"], stream=True, timeout=300) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(zip_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    pct = done * 100 // total
                    print(f"\r[..] {pct:3d}% ({done // (1 << 20)} MB)", end="", flush=True)
    print()

    try:
        target = extract_engine(zip_path)
    finally:
        zip_path.unlink(missing_ok=True)
    return target


def smoke_test() -> str:
    """Run a trivial UCI command to prove the engine works."""
    import chess.engine

    engine = chess.engine.SimpleEngine.popen_uci(str(ENGINE_EXE))
    try:
        info = engine.analyse(chess.Board(), chess.engine.Limit(time=0.1))
        score = info["score"].white().score(mate_score=10000)
        return f"startpos eval cp={score}"
    finally:
        engine.quit()


def main() -> int:
    # 1. Ensure dependencies are installed into THIS venv
    try:
        import flask  # noqa: F401
        import chess  # noqa: F401
        import requests as _rq  # noqa: F401
        print("[OK] Python dependencies are installed.")
    except ImportError:
        print("[..] Installing dependencies into .venv...")
        pip = Path(sys.executable).parent / "pip.exe"
        import subprocess
        result = subprocess.run(
            [str(pip), "install", "-r", str(BASE_DIR / "requirements.txt")],
        )
        if result.returncode != 0:
            print("[FAIL] pip install failed. See RUN.txt troubleshooting.")
            return 1
        print("[OK] Dependencies installed.")

    # 2. Engine present?
    if ENGINE_EXE.exists():
        print(f"[OK] Stockfish already present: {ENGINE_EXE}")
    else:
        ENGINE_DIR.mkdir(exist_ok=True)
        try:
            download_stockfish()
            print(f"[OK] Downloaded to {ENGINE_EXE}")
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] Auto-download failed: {exc}")
            print("       Download Stockfish manually and put stockfish.exe in engine\\")
            print("       (see RUN.txt troubleshooting), then re-run setup.py.")
            return 1

    # 3. Smoke test
    try:
        result = smoke_test()
        print(f"[OK] Stockfish is ready ({result})")
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] Stockfish did not run: {exc}")
        return 1

    print()
    print("Setup complete. Start the app with:")
    print("    .venv\\Scripts\\python.exe app.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
