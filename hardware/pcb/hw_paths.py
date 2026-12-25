"""Shared path discovery for the hardware generator scripts.

Every location is derived from this file's own position or from the KiCad install that is running
the script, so the repository can be moved or cloned to another machine without editing paths.

Optional environment overrides:
  KICAD_ROOT        KiCad install folder (the one that contains bin/ and share/)
  FREEROUTING_CLI   full path of freerouting-cli(.exe)
  HOLOPET_HW_SCRATCH  folder for throw-away intermediate files (defaults to the system temp dir)
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

PCB_DIR = Path(__file__).resolve().parent
HARDWARE_DIR = PCB_DIR.parent
REPO_ROOT = HARDWARE_DIR.parent

_EXE = ".exe" if os.name == "nt" else ""


def _has_cli(root: Path) -> bool:
    return (root / "bin" / f"kicad-cli{_EXE}").exists()


def _find_kicad_root() -> Path:
    candidates: list[Path] = []
    env_root = os.environ.get("KICAD_ROOT", "").strip()
    if env_root:
        candidates.append(Path(env_root))
    # KiCad's bundled interpreter lives in <root>/bin/python.exe
    candidates.append(Path(sys.executable).resolve().parent.parent)
    cli = shutil.which("kicad-cli")
    if cli:
        candidates.append(Path(cli).resolve().parent.parent)
    for base_env, sub in (("LOCALAPPDATA", "Programs/KiCad"), ("ProgramFiles", "KiCad")):
        base = os.environ.get(base_env, "").strip()
        if not base:
            continue
        parent = Path(base) / sub
        if parent.is_dir():
            candidates.extend(sorted((p for p in parent.iterdir() if p.is_dir()), reverse=True))
    for cand in candidates:
        if _has_cli(cand):
            return cand
    raise RuntimeError(
        "KiCad not found. Run this script with KiCad's bundled python, or set KICAD_ROOT "
        "to the KiCad install folder (the one containing bin/kicad-cli)."
    )


KICAD_ROOT = _find_kicad_root()
KICAD_CLI = str(KICAD_ROOT / "bin" / f"kicad-cli{_EXE}")
FP_ROOT = str(KICAD_ROOT / "share" / "kicad" / "footprints")
SYM_DIR = str(KICAD_ROOT / "share" / "kicad" / "symbols")

FREEROUTING = os.environ.get("FREEROUTING_CLI", "").strip() or str(
    REPO_ROOT / "tools" / "freerouting" / f"freerouting-cli{_EXE}"
)


def scratch_dir(name: str) -> Path:
    """Return (and create) a throw-away working folder outside the repository."""
    base = os.environ.get("HOLOPET_HW_SCRATCH", "").strip() or os.path.join(tempfile.gettempdir(), "ai_holopet_hw")
    path = Path(base) / name
    path.mkdir(parents=True, exist_ok=True)
    return path
