"""Fetch the official v2.1.1 android-arm64 7z volumes with ranged chunks.

The APK ships `lib/arm64-v8a/libclannad_op_audio.so`, a prebuilt FFmpeg helper
that `packaging/android/build.py` would otherwise have to cross-compile with
POSIX make (unavailable on this Windows host). Reusing the official binary
keeps the LGPL obligations intact because both licence artefacts travel
alongside it inside the same archive.

    python fetch_official.py [--workers 8]
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "official"
BASE = ("https://github.com/MuRongxin/CLANNAD-remake/releases/download/"
        "v2.1.1/clannad-remake-v2.1.1-android-arm64.7z.")
CHUNK = 16 << 20
VOLUMES = {"001": 2097152000, "002": 271612299}


def fetch(url, start, end, dest):
    for attempt in range(8):
        subprocess.run(
            ["curl", "-sL", "--noproxy", "*", "--retry", "5", "--retry-all-errors",
             "--retry-delay", "2", "--max-time", "300",
             "-r", f"{start}-{end}", "-o", str(dest), url],
            capture_output=True,
        )
        if dest.is_file() and dest.stat().st_size == end - start + 1:
            return None
        time.sleep(1 + attempt)
    return (url, start, end, dest.stat().st_size if dest.is_file() else -1)


def main():
    workers = 8
    if "--workers" in sys.argv:
        workers = int(sys.argv[sys.argv.index("--workers") + 1])
    OUT.mkdir(exist_ok=True)
    jobs = []
    for volume, size in VOLUMES.items():
        dest = OUT / f"clannad-remake-v2.1.1-android-arm64.7z.{volume}"
        if dest.is_file() and dest.stat().st_size == size:
            print(f"已有完整卷 {volume} ({size / 1e6:.0f} MB)")
            continue
        parts = OUT / f"parts-{volume}"
        parts.mkdir(exist_ok=True)
        total = (size + CHUNK - 1) // CHUNK
        for n in range(total):
            start = n * CHUNK
            end = min(start + CHUNK - 1, size - 1)
            piece = parts / f"{n:05d}"
            if piece.is_file() and piece.stat().st_size == end - start + 1:
                continue
            jobs.append((BASE + volume, start, end, piece))
        jobs.append(("MERGE", dest, parts, total))
    print(f"待下载分块 {sum(1 for j in jobs if j[0] != 'MERGE')}，"
          f"合计 {sum(VOLUMES.values()) / 1e6:.0f} MB", flush=True)

    failures = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [j for j in jobs if j[0] != "MERGE"]
        for result in pool.map(lambda job: fetch(*job), pending):
            if result:
                failures.append(result)
    print(f"分块完成，失败 {len(failures)}", flush=True)
    for f in failures[:5]:
        print("FAIL", f)

    for url, dest, parts, total in [j for j in jobs if j[0] == "MERGE"]:
        if not all((parts / f"{n:05d}").is_file() for n in range(total)):
            print(f"跳过合并 {dest.name}：分块不全")
            continue
        with dest.open("wb") as out:
            for n in range(total):
                out.write((parts / f"{n:05d}").read_bytes())
        expected = VOLUMES[dest.name.rsplit(".", 1)[-1]]
        print(f"{dest.name} {dest.stat().st_size:,} / {expected:,} 字节"
              f" {'OK' if dest.stat().st_size == expected else 'SIZE MISMATCH'}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
