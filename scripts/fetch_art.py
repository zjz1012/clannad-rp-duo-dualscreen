"""Fetch assets/art file by file, verifying each against the commit tree.

git's promisor fetch is all-or-nothing: a 3 GB pack died at 99% and lost the
whole transfer. Per-file HTTP with retries keeps every completed byte.

    python fetch_art.py [--workers 8]
"""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT / "upstream"
PREFIX = "https://raw.githubusercontent.com/MuRongxin/CLANNAD-remake/android_platform/"
SYMLINK_MODE = "120000"


def wanted():
    tree = json.loads((ROOT / "tree.json").read_text(encoding="utf-8"))
    for entry in tree["tree"]:
        if entry["type"] != "blob":
            continue
        path = entry["path"]
        if not path.startswith("assets/art/"):
            continue
        if entry.get("mode") == SYMLINK_MODE:
            continue
        yield path, entry.get("size", 0)


def download(path, size):
    dest = REPO / path
    if dest.is_file() and dest.stat().st_size == size:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(5):
        subprocess.run(
            ["curl", "-sL", "--noproxy", "*", "--retry", "3", "--retry-all-errors",
             "--max-time", "600", "-o", str(dest), PREFIX + path],
            capture_output=True,
        )
        if dest.is_file() and dest.stat().st_size == size:
            return None
    got = dest.stat().st_size if dest.is_file() else -1
    return (path, size, got)


def main():
    workers = 8
    if "--workers" in sys.argv:
        workers = int(sys.argv[sys.argv.index("--workers") + 1])
    jobs = list(wanted())
    print(f"{len(jobs)} 个文件，{sum(s for _, s in jobs) / 1e6:.0f} MB", flush=True)
    failures = []
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(lambda job: download(*job), jobs):
            done += 1
            if result:
                failures.append(result)
            if done % 200 == 0:
                print(f"  {done}/{len(jobs)} 失败 {len(failures)}", flush=True)
    for path, size, got in failures:
        print(f"FAIL {path} 期望 {size} 实得 {got}")
    print(f"完成，失败 {len(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
