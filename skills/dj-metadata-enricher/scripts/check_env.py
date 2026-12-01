#!/usr/bin/env python3
"""
DJ Metadata Enricher — Cross-Platform Environment Preflight & Path Helper.

Uses ONLY the Python standard library. Verifies:
- Python >= 3.9
- Presence of skill files inside <SKILL_DIR>
- `mutagen` availability (checks <SKILL_DIR>/.venv first, then active interpreter)
- `ffmpeg` availability (PATH + standard macOS/Linux/Windows install paths)
- Last.fm API key configuration status (env LASTFM_API_KEY or ~/.dj-skills/config.json)
- Optional `--target <DIR_MUSICA>` validation, Part 1 layout detection, supported vs WAV
  file counts, and suggested isolated work/backup paths outside <DIR_MUSICA>.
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

SUPPORTED_WRITE_EXTS = {".mp3", ".m4a", ".mp4", ".flac", ".aif", ".aiff"}
UNSUPPORTED_AUDIO_EXTS = {".wav", ".ogg", ".opus", ".aac", ".wma"}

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

PART1_SPECIAL_DIRS = {
    "_REVISION",
    "10_Transitions",
    "11_Mashups_y_Bootlegs",
    "12_DJ_Tools",
}


def skill_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def venv_python_path(sdir: Path) -> Path:
    if os.name == "nt":
        return sdir / ".venv" / "Scripts" / "python.exe"
    return sdir / ".venv" / "bin" / "python"


def python_has_mutagen(py_exe: Path, is_current: bool = False) -> Optional[str]:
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


def check_lastfm_key_status() -> Dict[str, Any]:
    override = os.environ.get("DJ_SKILLS_CONFIG_DIR", "").strip()
    cfg_p = (Path(override).expanduser().resolve() if override else (Path.home() / ".dj-skills")) / "config.json"

    env_k = os.environ.get("LASTFM_API_KEY", "").strip()
    if env_k:
        masked = f"{env_k[:4]}...{env_k[-4:]}" if len(env_k) > 8 else "*" * len(env_k)
        return {"configured": True, "source": "env", "masked_key": masked, "config_path": str(cfg_p)}

    if cfg_p.is_file():
        try:
            data = json.loads(cfg_p.read_text(encoding="utf-8"))
            fk = str(data.get("lastfm_api_key") or "").strip()
            if fk:
                masked = f"{fk[:4]}...{fk[-4:]}" if len(fk) > 8 else "*" * len(fk)
                return {"configured": True, "source": "config_file", "masked_key": masked, "config_path": str(cfg_p)}
        except Exception:
            pass

    return {"configured": False, "source": "missing", "masked_key": "", "config_path": str(cfg_p)}


def sanitize_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    return slug[:60] or "music_library"


def inspect_target(target: Path) -> Dict[str, Any]:
    supported = 0
    in_revision = 0
    wav_or_other = 0
    detected_part1_dirs: List[str] = []

    for child in sorted(target.iterdir()):
        if child.is_dir() and child.name in PART1_SPECIAL_DIRS:
            detected_part1_dirs.append(child.name)

    for root, dirs, files in os.walk(target):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS)
        rel_root = Path(root).relative_to(target)
        under_rev = bool(rel_root.parts and rel_root.parts[0] == "_REVISION")
        for fn in files:
            if fn.startswith("."):
                continue
            ext = Path(fn).suffix.lower()
            if ext in SUPPORTED_WRITE_EXTS:
                if under_rev:
                    in_revision += 1
                else:
                    supported += 1
            elif ext in UNSUPPORTED_AUDIO_EXTS:
                wav_or_other += 1

    return {
        "supported_audio_files": supported,
        "revision_audio_files": in_revision,
        "wav_or_other_audio_files": wav_or_other,
        "part1_structure_detected": bool(detected_part1_dirs),
        "part1_special_dirs": detected_part1_dirs,
    }


def install_hints(sdir: Path, missing_mutagen: bool, missing_ffmpeg: bool, missing_key: bool) -> List[str]:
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
    if missing_key:
        hints.append(
            "Configurar Last.fm API key (gratis en https://www.last.fm/api/account/create): "
            f'python3 "{sdir / "scripts" / "config_lastfm.py"}" set --prompt  (o exportar LASTFM_API_KEY)'
        )
    return hints


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Preflight check for DJ Metadata Enricher."
    )
    parser.add_argument(
        "--target",
        default="",
        help="Optional target music library directory to validate and suggest work/backup paths.",
    )
    parser.add_argument(
        "--allow-missing-key",
        action="store_true",
        help="Do not fail exit status if only the Last.fm API key is not configured yet (useful during installation).",
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args()

    sdir = skill_dir()
    py_ver_ok = sys.version_info >= (3, 9)

    required_files = [
        sdir / "SKILL.md",
        sdir / "references" / "matching-and-variants.md",
        sdir / "scripts" / "config_lastfm.py",
        sdir / "scripts" / "resolve_metadata.py",
        sdir / "scripts" / "apply_metadata_safe.py",
    ]
    missing_files = [str(p.relative_to(sdir)) for p in required_files if not p.is_file()]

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
    lfm_status = check_lastfm_key_status()

    target_info: Optional[Dict[str, Any]] = None
    target_ok = True
    if args.target:
        raw_target = args.target.strip().strip('"').strip("'")
        tpath = Path(os.path.expandvars(raw_target)).expanduser().resolve()
        exists = tpath.is_dir()
        readable = exists and os.access(tpath, os.R_OK)
        writable = exists and os.access(tpath, os.W_OK)
        stats = inspect_target(tpath) if readable else {}
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = sanitize_slug(tpath.name or "library")
        base_work = Path.home() / ".dj-skills"
        target_info = {
            "path": str(tpath),
            "exists_dir": exists,
            "readable": readable,
            "writable": writable,
            **stats,
            "suggested_work_dir": str(base_work / "runs" / "metadata" / f"{slug}_{ts}"),
            "suggested_backup_dir": str(base_work / "backups" / "metadata" / f"{slug}_{ts}"),
            "cache_db": str(base_work / "cache" / "metadata_cache.sqlite"),
        }
        target_ok = bool(exists and readable)

    missing_mutagen = mutagen_ver is None
    missing_ffmpeg = ffmpeg_bin is None
    missing_key = not lfm_status["configured"]
    hints = install_hints(sdir, missing_mutagen, missing_ffmpeg, missing_key)

    deps_ready = bool(py_ver_ok and not missing_files and not missing_mutagen and not missing_ffmpeg and target_ok)
    ready = bool(deps_ready and (not missing_key or args.allow_missing_key))

    report: Dict[str, Any] = {
        "ready": ready,
        "deps_ready": deps_ready,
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
        "lastfm_api_key": lfm_status,
        "missing_skill_files": missing_files,
        "target": target_info,
        "install_hints": hints,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("=== DJ METADATA ENRICHER — PREFLIGHT ===")
        print(f"  Skill directory    : {report['skill_dir']}")
        print(f"  OS / Python        : {report['os']} / Python {report['python_version']} ({'OK' if py_ver_ok else 'REQUIRES >=3.9'})")
        print(f"  Recommended Python : {report['recommended_python']}")
        print(f"  mutagen            : {'OK (' + str(mutagen_ver) + ', ' + mutagen_source + ')' if not missing_mutagen else 'MISSING'}")
        print(f"  ffmpeg             : {'OK (' + str(ffmpeg_bin) + ')' if not missing_ffmpeg else 'MISSING'}")
        if lfm_status["configured"]:
            print(f"  Last.fm API key    : OK ({lfm_status['masked_key']}, {lfm_status['source']})")
        else:
            print("  Last.fm API key    : NOT CONFIGURED (required before Phase 1 lookup)")
        if missing_files:
            print(f"  Missing skill files: {missing_files}")
        if target_info is not None:
            print(f"  Target dir         : {target_info['path']}")
            print(f"  Target accessible  : exists={target_info['exists_dir']} read={target_info['readable']} write={target_info['writable']}")
            if target_info["readable"]:
                print(f"  Supported audio    : {target_info['supported_audio_files']} tracks (MP3/M4A/MP4/FLAC/AIFF)")
                if target_info["revision_audio_files"]:
                    print(f"  In _REVISION/      : {target_info['revision_audio_files']} tracks (skipped by default)")
                if target_info["wav_or_other_audio_files"]:
                    print(f"  WAV / other audio  : {target_info['wav_or_other_audio_files']} tracks (skipped safely)")
                if target_info["part1_structure_detected"]:
                    print(f"  Part 1 layout      : YES ({', '.join(target_info['part1_special_dirs'])})")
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
