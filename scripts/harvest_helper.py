"""Harvest the FFmpeg helper out of the official v2.1.1 android-arm64 package.

Layout confirmed: the 7z volumes hold one uncompressed APK, which is itself a
zip carrying `lib/arm64-v8a/libclannad_op_audio.so` plus the two LGPL artefacts
under `assets/licenses/ffmpeg/`.

`packaging/android/build.py` wants all three flattened into a single directory
when `CLANNAD_PREBUILT_AUDIO_HELPER` is set.

    python harvest_helper.py
"""
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OFFICIAL = ROOT / "official"
SEVEN_Z = OFFICIAL / "clannad-v2.1.1-android-arm64.7z"
APK = OFFICIAL / "clannad-remake-v2.1.1-android-arm64.apk"
HELPER = OFFICIAL / "helper"

WANTED = {
    "lib/arm64-v8a/libclannad_op_audio.so": "libclannad_op_audio.so",
    "assets/licenses/ffmpeg/COPYING.LGPLv2.1": "COPYING.LGPLv2.1",
    "assets/licenses/ffmpeg/ffmpeg-8.1.4.tar.xz": "ffmpeg-8.1.4.tar.xz",
}


def join_volumes():
    if SEVEN_Z.is_file() and SEVEN_Z.stat().st_size > 2_300_000_000:
        return SEVEN_Z
    parts = [OFFICIAL / f"clannad-remake-v2.1.1-android-arm64.7z.{n}"
             for n in ("001", "002")]
    missing = [p.name for p in parts if not p.is_file()]
    if missing:
        raise SystemExit(f"分卷不齐：{missing}")
    print("合并分卷（约 2.37 GB）…", flush=True)
    with SEVEN_Z.open("wb") as out:
        for part in parts:
            with part.open("rb") as src:
                shutil.copyfileobj(src, out, 1 << 20)
    return SEVEN_Z


def unpack_apk():
    import py7zr

    if APK.is_file() and APK.stat().st_size > 2_300_000_000:
        return APK
    archive = join_volumes()
    print("从 7z 取出 APK（store 模式，纯复制）…", flush=True)
    with py7zr.SevenZipFile(archive, "r") as z:
        names = z.getnames()
        if len(names) != 1:
            raise SystemExit(f"期望单个 APK，实际 {names}")
        z.extract(path=OFFICIAL, targets=names)
        produced = OFFICIAL / names[0]
        if produced != APK:
            produced.replace(APK)
    return APK


def main():
    apk = unpack_apk()
    print(f"APK {apk.stat().st_size:,} 字节", flush=True)
    HELPER.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(apk) as z:
        available = set(z.namelist())
        for source, flat in WANTED.items():
            if source not in available:
                print(f"  缺 {source}")
                return 1
            with z.open(source) as src, (HELPER / flat).open("wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            size = (HELPER / flat).stat().st_size
            print(f"  {size:>12,}  {flat}")
        # 证明这对得上：FFmpeg 构建脚本自己就是许可声明的一部分。
        helper_so = HELPER / "libclannad_op_audio.so"
        head = helper_so.read_bytes()[:4]
        if head != b"\x7fELF":
            print(f"警告：helper 不是 ELF（前 4 字节 {head}）")
            return 1
        machine = int.from_bytes(helper_so.read_bytes()[18:20], "little")
        if machine != 183:
            print(f"警告：不是 aarch64（e_machine={machine}）")
            return 1
    print(f"\nhelper 就绪：{HELPER}")
    print(f"  CLANNAD_PREBUILT_AUDIO_HELPER={HELPER}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
