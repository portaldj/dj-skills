#!/usr/bin/env python3
"""
DJ Open Format Music Curator — Cross-Platform Environment Preflight & Path Helper.

Uses ONLY the Python standard library so it always runs even before dependencies
are installed. Verifies:
- Python >= 3.9
- Presence of skill references and pipeline scripts inside <SKILL_DIR>
- `mutagen` availability (checks <SKILL_DIR>/.venv first, then active interpreter)
- `ffmpeg` availability (PATH + standard macOS/Linux/Windows install paths)
- Optional `--target <DIR_MUSICA>` validation, quick audio file count, and
  suggested isolated work/backup paths outside <DIR_MUSICA>.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

AUDIO_EXTS = {
    ".mp3", ".m4a", ".mp4", ".wav", ".aif", ".aiff",
    ".flac", ".ogg", ".opus", ".aac", ".wma",
}

IGNORED_DIRS = {
    "__MACOSX",
    "$RECYCLE.BIN",
    "System Volume Information",
    ".Spotlight-V100",
    ".Trashes",
    ".fseventsd",
    ".TemporaryItems",
    ".git",
    ".svn",
    ".hg",
}


def skill_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def venv_python_path(sdir: Path) -> Path:
    if os.name == "nt":
        return sdir / ".venv" / "Scripts" / "python.exe"
    return sdir / ".venv" / "bin" / "python"


def python_has_mutagen(py_exe: Path, is_current: bool = False) -> Optional[str]:
    """Return mutagen version string if importable by py_exe, else None."""
    if is_current:
        try:
            if importlib.util.find_spec("mutagen") is None:
                return None
            import mutagen  # type: ignore
            return getattr(mutagen, "version_string", "installed")
        except Exception:
            return None

    if not py_exe.exists():
        return None
    try:
        res = subprocess.run(
            [str(py_exe), "-c", "import mutagen; print(getattr(mutagen, 'version_string', 'installed'))"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().splitlines()[-1]
    except Exception:
        pass
    return None


def find_ffmpeg() -> Optional[str]:
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates: List[Path] = []
    if os.name == "nt":
        for root in (os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", ""), "C:\\ffmpeg"):
            if not root:
                continue
            candidates.append(Path(root) / "ffmpeg" / "bin" / "ffmpeg.exe")
            candidates.append(Path(root) / "bin" / "ffmpeg.exe")
    else:
        candidates.extend([
            Path("/opt/homebrew/bin/ffmpeg"),
            Path("/usr/local/bin/ffmpeg"),
            Path("/usr/bin/ffmpeg"),
            Path("/opt/local/bin/ffmpeg"),
        ])
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def ffmpeg_version(ffmpeg_bin: str) -> Optional[str]:
    try:
        res = subprocess.run(
            [ffmpeg_bin, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if res.returncode == 0 and res.stdout:
            return res.stdout.splitlines()[0].strip()
    except Exception:
        pass
    return None


def sanitize_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    return slug[:60] or "music_library"


def quick_count_audio(target: Path) -> Dict[str, int]:
    audio_count = 0
    non_audio_count = 0
    for root, dirs, files in os.walk(target):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS)
        for fn in files:
            if fn.startswith("."):
                continue
            if Path(fn).suffix.lower() in AUDIO_EXTS:
                audio_count += 1
            else:
                non_audio_count += 1
    return {"audio_files": audio_count, "non_audio_files": non_audio_count}


def install_hints(sdir: Path, missing_mutagen: bool, missing_ffmpeg: bool) -> List[str]:
    hints: List[str] = []
    sys_name = platform.system().lower()
    if missing_mutagen:
        if os.name == "nt":
            hints.append(
                f'Instalar mutagen (venv aislado): python -m venv "{sdir / ".venv"}" && '
                f'"{sdir / ".venv" / "Scripts" / "pip.exe"}" install -r "{sdir / "requirements.txt"}"'
            )
        else:
            hints.append(
                f'Instalar mutagen (venv aislado): python3 -m venv "{sdir / ".venv"}" && '
                f'"{sdir / ".venv" / "bin" / "pip"}" install -r "{sdir / "requirements.txt"}"'
            )
    if missing_ffmpeg:
        if sys_name == "darwin":
            hints.append("Instalar FFmpeg (macOS): brew install ffmpeg")
        elif sys_name == "windows":
            hints.append("Instalar FFmpeg (Windows): winget install Gyan.FFmpeg  (o: choco install ffmpeg)")
        else:
            hints.append("Instalar FFmpeg (Linux): sudo apt install ffmpeg  (o: sudo dnf install ffmpeg)")
    return hints


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Preflight check for DJ Open Format Music Curator."
    )
    parser.add_argument(
        "--target",
        default="",
        help="Optional target music directory to validate and generate suggested work/backup paths.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON.",
    )
    args = parser.parse_args()

    sdir = skill_dir()
    py_ver_ok = sys.version_info >= (3, 9)

    required_files = [
        sdir / "SKILL.md",
        sdir / "references" / "approved-taxonomy.md",
        sdir / "scripts" / "audit_library.py",
        sdir / "scripts" / "organize_library.py",
        sdir / "scripts" / "strip_covers_safe.py",
    ]
    missing_files = [str(p.relative_to(sdir)) for p in required_files if not p.is_file()]

    # Prefer skill-local .venv if it exists and has mutagen; else check active interpreter
    vpy = venv_python_path(sdir)
    mutagen_ver: Optional[str] = None
    recommended_python = sys.executable
    mutagen_source = "missing"

    if vpy.is_file():
        v_ver = python_has_mutagen(vpy, is_current=False)
        if v_ver:
            mutagen_ver = v_ver
            recommended_python = str(vpy)
            mutagen_source = "skill_venv"

    if mutagen_ver is None:
        sys_ver = python_has_mutagen(Path(sys.executable), is_current=True)
        if sys_ver:
            mutagen_ver = sys_ver
            recommended_python = sys.executable
            mutagen_source = "active_python"

    ffmpeg_bin = find_ffmpeg()
    ffmpeg_ver = ffmpeg_version(ffmpeg_bin) if ffmpeg_bin else None

    target_info: Optional[Dict[str, Any]] = None
    target_ok = True
    if args.target:
        raw_target = args.target.strip().strip('"').strip("'")
        tpath = Path(os.path.expandvars(raw_target)).expanduser().resolve()
        exists = tpath.is_dir()
        readable = exists and os.access(tpath, os.R_OK)
        writable = exists and os.access(tpath, os.W_OK)
        counts = quick_count_audio(tpath) if readable else {"audio_files": 0, "non_audio_files": 0}
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = sanitize_slug(tpath.name or "library")
        base_work = Path.home() / ".dj-open-format-curator"
        target_info = {
            "path": str(tpath),
            "exists_dir": exists,
            "readable": readable,
            "writable": writable,
            "audio_files": counts["audio_files"],
            "non_audio_files": counts["non_audio_files"],
            "suggested_work_dir": str(base_work / "runs" / f"{slug}_{ts}"),
            "suggested_backup_dir": str(base_work / "backups" / f"{slug}_{ts}" / "cover_backup"),
        }
        target_ok = bool(exists and readable)

    missing_mutagen = mutagen_ver is None
    missing_ffmpeg = ffmpeg_bin is None
    hints = install_hints(sdir, missing_mutagen, missing_ffmpeg)
    ready = bool(py_ver_ok and not missing_files and not missing_mutagen and not missing_ffmpeg and target_ok)

    report: Dict[str, Any] = {
        "ready": ready,
        "os": platform.system(),
        "skill_dir": str(sdir),
        "python_version": platform.python_version(),
        "python_version_ok": py_ver_ok,
        "recommended_python": recommended_python,
        "mutagen_ok": not missing_mutagen,
        "mutagen_version": mutagen_ver,
        "mutagen_source": mutagen_source,
        "ffmpeg_ok": not missing_ffmpeg,
        "ffmpeg_path": ffmpeg_bin,
        "ffmpeg_version": ffmpeg_ver,
        "missing_skill_files": missing_files,
        "target": target_info,
        "install_hints": hints,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("=== DJ OPEN FORMAT MUSIC CURATOR — PREFLIGHT ===")
        print(f"  Skill directory    : {report['skill_dir']}")
        print(f"  OS / Python        : {report['os']} / Python {report['python_version']} ({'OK' if py_ver_ok else 'REQUIRES >=3.9'})")
        print(f"  Recommended Python : {report['recommended_python']}")
        print(f"  mutagen            : {'OK (' + str(mutagen_ver) + ', ' + mutagen_source + ')' if not missing_mutagen else 'MISSING'}")
        print(f"  ffmpeg             : {'OK (' + str(ffmpeg_bin) + ')' if not missing_ffmpeg else 'MISSING'}")
        if missing_files:
            print(f"  Missing skill files: {missing_files}")
        if target_info is not None:
            print(f"  Target dir         : {target_info['path']}")
            print(f"  Target accessible  : exists={target_info['exists_dir']} read={target_info['readable']} write={target_info['writable']}")
            if target_info["readable"]:
                print(f"  Detected audio     : {target_info['audio_files']} audio files (+ {target_info['non_audio_files']} non-audio)")
                print(f"  Suggested work dir : {target_info['suggested_work_dir']}")
                print(f"  Suggested backup   : {target_info['suggested_backup_dir']}")
        if hints:
            print("\nAction required:")
            for h in hints:
                print(f"  - {h}")
        print(f"\nStatus: {'READY' if ready else 'NOT READY'}")

    raise SystemExit(0 if ready else 1)


if __name__ == "__main__":
    main()
