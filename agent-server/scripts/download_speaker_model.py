"""Download & verify the default 3D-Speaker CAM++ ONNX model for neural speaker verification."""

from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

MODEL_FILENAME = "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    f"speaker-recongition-models/{MODEL_FILENAME}"
)
MODEL_SHA256 = "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b"
DEFAULT_DEST = Path(__file__).resolve().parent.parent / "models" / MODEL_FILENAME


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def download_model(dest: Path = DEFAULT_DEST, url: str = MODEL_URL, expected_sha256: str = MODEL_SHA256) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        actual = _sha256_file(dest)
        if actual == expected_sha256.lower():
            print(f"[OK] Model already present and verified: {dest}")
            return dest
        print(f"[WARN] Existing model checksum mismatch ({actual}), re-downloading...")

    tmp = dest.with_suffix(".onnx.part")
    print(f"[DOWNLOAD] {url}")
    with urllib.request.urlopen(url, timeout=120) as resp, tmp.open("wb") as out:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)

    actual = _sha256_file(tmp)
    if actual != expected_sha256.lower():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"SHA256 mismatch: expected {expected_sha256}, got {actual}")

    os.replace(tmp, dest)
    print(f"[OK] Saved verified CAM++ ONNX model ({dest.stat().st_size:,} bytes): {dest}")
    return dest


if __name__ == "__main__":
    try:
        target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DEST
        download_model(target)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
