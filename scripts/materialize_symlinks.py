"""Materialize git symlinks as real copies.

Windows checkouts default to `core.symlinks=false`, so every symlink in the
repository becomes a small text file holding its target path. `build.rs` asserts
the PNG magic on every art file, so those placeholders abort the build.

This walks the symlink entries of HEAD and replaces each placeholder with a
byte copy of its target. Idempotent, and safe to re-run after a new checkout.

    python tools/materialize_symlinks.py [--check]
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def symlinks():
    listing = subprocess.run(
        ["git", "ls-tree", "-r", "HEAD"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    for line in listing.splitlines():
        meta, _, path = line.partition("\t")
        mode, kind, _sha = meta.split()
        if mode == "120000" and kind == "blob":
            yield path


def resolve(path):
    """Follow a chain of link placeholders until a real file shows up."""
    seen = set()
    current = ROOT / path
    while current.is_file() and current not in seen:
        seen.add(current)
        if current.stat().st_size > 4096:
            return current
        text = current.read_text(encoding="utf-8", errors="strict").strip()
        nxt = current.parent / text
        if not nxt.exists():
            return None
        current = nxt
    return None


def main():
    check = "--check" in sys.argv
    broken = []
    for path in symlinks():
        link = ROOT / path
        if not link.is_file():
            broken.append((path, "missing"))
            continue
        target = resolve(path)
        if target is None:
            broken.append((path, "target not found"))
            continue
        if link.read_bytes() == target.read_bytes():
            continue
        if check:
            print(f"would replace {path} <- {target.relative_to(ROOT)}")
            continue
        link.write_bytes(target.read_bytes())
        print(f"replaced {path} <- {target.relative_to(ROOT)}")
    for path, why in broken:
        print(f"skipped {path}: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
