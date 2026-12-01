#!/usr/bin/env python3
"""
DJ Open Format Music Curator — Phase 1A Read-Only Audit & Forensic Scanner.

Extracts complete audio metadata (MP3, M4A, MP4, FLAC, WAV, AIFF, OGG, OPUS, AAC, WMA),
detects incomplete tags, embedded covers, Serato GEOB frames, Clean/Dirty markers,
and runs a full-library audio-stream MD5 duplicate scan plus 3-window (start/mid/end)
PCM envelope verification for near-duplicates and Clean/Dirty edge pairs.

Strictly READ-ONLY: never modifies, moves, or deletes any audio file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _ensure_mutagen_or_reexec() -> None:
    try:
        import mutagen  # noqa: F401
        return
    except ImportError:
        sdir = Path(__file__).resolve().parent.parent
        vpy = sdir / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if vpy.is_file() and os.environ.get("_DJ_CURATOR_REEXEC") != "1":
            env = os.environ.copy()
            env["_DJ_CURATOR_REEXEC"] = "1"
            if os.name == "nt":
                raise SystemExit(subprocess.call([str(vpy), *sys.argv], env=env))
            os.execve(str(vpy), [str(vpy), *sys.argv], env)
        raise SystemExit(
            "ERROR: Missing dependency 'mutagen'.\n"
            f'Install with: "{sys.executable}" -m pip install -r "{sdir / "requirements.txt"}"\n'
            f'Or run: "{sys.executable}" "{sdir / "scripts" / "check_env.py"}"'
        )


_ensure_mutagen_or_reexec()

import mutagen  # noqa: E402
from mutagen.flac import FLAC  # noqa: E402
from mutagen.id3 import ID3  # noqa: E402
from mutagen.mp4 import MP4  # noqa: E402

AUDIO_EXTS = {
    ".mp3", ".m4a", ".mp4", ".wav", ".aif", ".aiff",
    ".flac", ".ogg", ".opus", ".aac", ".wma",
}

AUDIO_EXT_RE = r"\.(mp3|m4a|mp4|flac|wav|aiff|aif|ogg|opus|aac|wma)+$"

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

CYRILLIC_MAP = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x",
    "А": "A", "Е": "E", "О": "O", "Р": "P", "С": "C", "У": "Y", "Х": "X",
    "И": "e", "и": "e", "Ш": "o", "ш": "o", "Ъ": "u", "ъ": "u",
    "Д": "a", "д": "a", "ñ": "n", "Ñ": "N",
})

FFMPEG_BIN: str = "ffmpeg"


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


def safe_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return ", ".join(str(x) for x in val if x is not None).strip()
    return str(val).strip()


def norm_text(s: str, drop_connectors: bool = False) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.translate(CYRILLIC_MAP).lower()
    if drop_connectors:
        s = re.sub(r"\b(ft|feat|featuring|vs|x|y|and)\b", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def detect_cd_status(filename: str, title: str) -> str:
    stem = re.sub(AUDIO_EXT_RE, "", filename, flags=re.I)
    has_dirty = bool(re.search(r"(?i)(?:[\(\[\-\s]|^)dirty(?:\b|[\)\]\s\-])|\bexplicit\b", stem))
    has_clean = bool(re.search(r"(?i)(?:[\(\[\-\s]|^)(?:super\s*)?clean(?:\b|[\)\]\s\-])", stem))
    if not has_dirty and not has_clean:
        has_dirty = bool(re.search(r"(?i)\b(dirty|explicit)\b", title))
        has_clean = bool(re.search(r"(?i)\b(super\s*)?clean\b", title))
    if has_dirty and has_clean:
        return "BOTH"
    if has_dirty:
        return "DIRTY"
    if has_clean:
        return "CLEAN"
    return "UNMARKED"


def extract_effective_bpm(bpm_tag: str, comment: str, filename: str) -> Optional[float]:
    if bpm_tag:
        m = re.search(r"(\d{2,3}(?:\.\d+)?)", bpm_tag)
        if m:
            val = float(m.group(1))
            if 50 <= val <= 200:
                return round(val, 1)
    if comment:
        m = re.search(r"\b\d{1,2}[AB]\s*-\s*(\d{2,3})\b", comment)
        if m:
            val = float(m.group(1))
            if 50 <= val <= 200:
                return val
    m = re.search(r"\b(\d{2,3})\s*bpm\b", filename, re.I)
    if m:
        val = float(m.group(1))
        if 50 <= val <= 200:
            return val
    return None


def clean_version_key(filename: str) -> str:
    s = re.sub(AUDIO_EXT_RE, "", filename, flags=re.I)
    s = re.sub(r"\(\d+\)$", "", s)
    s = re.sub(r"\s+\d{1,2}[AB]\s+\d{2,3}(?:\.\d+)?$", "", s, flags=re.I)
    s = re.sub(r"\s+\d{2,3}\s*bpm$", "", s, flags=re.I)
    s = re.sub(r"\((?:Europa,\s*)?Latino\)", "", s, flags=re.I)
    s = re.sub(r"(?i)\b(?:super\s*)?clean\b", "", s)
    s = re.sub(r"(?i)\b(?:dirty|explicit)\b", "", s)
    return norm_text(s, drop_connectors=False)


def detect_tool_hints(filename: str) -> Dict[str, Any]:
    hints: Dict[str, Any] = {
        "standalone_acapella": False,
        "standalone_instrumental": False,
        "transition_hint": None,
        "mashup_hint": False,
    }
    # Standalone Acapella (explicitly excludes Acapella Intro/Starter/Break/Out)
    if re.search(r"(?i)\b(acap|acapella|acappella)\b", filename):
        is_intro_or_break = bool(re.search(
            r"(?i)(acap\w*\s*[-]?\s*(in|out|intro|outro|starter|break|breakdown|hook|drop|start|beat|chorus|edit|loop|first|hype)"
            r"|intro\s*[\+\-]?\s*acap|break\w*\s*acap|starter\s*acap|percapella)",
            filename,
        ))
        if not is_intro_or_break and re.search(
            r"(?i)\(\s*(?:clean\s+|dirty\s+|dj\s*city\s+|studio\s+|diy\s+)?acap(?:ella)?(?:\s*[-]\s*(?:diy\s*)?(?:clean|dirty)?)?\s*\)",
            filename,
        ):
            hints["standalone_acapella"] = True

    if re.search(r"(?i)\(\s*(?:inst|instrumental)(?:\s*[-]\s*(?:clean|dirty))?\s*\)", filename):
        hints["standalone_instrumental"] = True

    n = norm_text(filename, drop_connectors=False)
    has_trans_kw = bool(re.search(r"\b(trans|transition|transtion|segue|segway|wordplay)\b", n))
    for m in re.finditer(r"\b(\d{2,3})\s*(?:to|\s)\s*(\d{2,3})\b", filename.replace("-", " to ")):
        a, b = int(m.group(1)), int(m.group(2))
        ctx = filename[max(0, m.start() - 12):m.start()].lower()
        if "vol" in ctx or "part" in ctx:
            continue
        if 60 <= a <= 185 and 60 <= b <= 185 and abs(a - b) >= 4:
            if has_trans_kw or re.search(r"(?i)(bpm|mashup|edit|bootleg|mix|open\s*caserio|breakdown)", filename):
                hints["transition_hint"] = ("UP" if b > a else "DOWN", a, b)
                break
    if hints["transition_hint"] is None and has_trans_kw:
        hints["transition_hint"] = ("SEGUE", None, None)

    if re.search(r"\b(mashup|mash\s*up|marsshup|smashup|multiblend|blend)\b", n):
        hints["mashup_hint"] = True
    return hints


def extract_tags(filepath: Path, target_dir: Path) -> Dict[str, Any]:
    ext = filepath.suffix.lower()
    info: Dict[str, Any] = {
        "filename": filepath.name,
        "rel_path": filepath.relative_to(target_dir).as_posix(),
        "ext": ext,
        "size_bytes": filepath.stat().st_size,
        "duration": None,
        "bitrate": None,
        "sample_rate": None,
        "artist": "",
        "title": "",
        "album": "",
        "album_artist": "",
        "genre": "",
        "year": "",
        "bpm": "",
        "effective_bpm": None,
        "key": "",
        "comment": "",
        "grouping": "",
        "publisher": "",
        "composer": "",
        "has_cover": False,
        "cover_count": 0,
        "cover_mime": [],
        "has_serato_geob": False,
        "id3_version": None,
        "cd_status": "UNMARKED",
        "vkey": clean_version_key(filepath.name),
        "hints": detect_tool_hints(filepath.name),
        "error": None,
    }
    try:
        audio = mutagen.File(str(filepath))
        if audio is None:
            info["error"] = "mutagen returned None"
            return info

        if hasattr(audio, "info") and audio.info:
            info["duration"] = round(getattr(audio.info, "length", 0) or 0, 2)
            info["bitrate"] = getattr(audio.info, "bitrate", None)
            info["sample_rate"] = getattr(audio.info, "sample_rate", None)

        tags = audio.tags
        if tags is not None:
            if isinstance(tags, ID3) or ext == ".mp3":
                info["id3_version"] = list(tags.version) if hasattr(tags, "version") else None

                def get_id3(frame_id: str) -> str:
                    f = tags.get(frame_id)
                    return "" if f is None else safe_str(getattr(f, "text", f))

                info["artist"] = get_id3("TPE1")
                info["title"] = get_id3("TIT2")
                info["album"] = get_id3("TALB")
                info["album_artist"] = get_id3("TPE2")
                info["genre"] = get_id3("TCON")
                info["year"] = get_id3("TDRC") or get_id3("TYER") or get_id3("TORY")
                info["bpm"] = get_id3("TBPM")
                info["key"] = get_id3("TKEY")
                info["grouping"] = get_id3("TIT1")
                info["publisher"] = get_id3("TPUB")
                info["composer"] = get_id3("TCOM")
                comms = [safe_str(getattr(v, "text", "")) for k, v in tags.items() if k.startswith("COMM")]
                info["comment"] = " | ".join(c for c in comms if c)
                apics = [v for k, v in tags.items() if k.startswith("APIC")]
                info["cover_count"] = len(apics)
                info["has_cover"] = len(apics) > 0
                info["cover_mime"] = [getattr(a, "mime", "") for a in apics]
                info["has_serato_geob"] = any(k.startswith("GEOB") and "serato" in k.lower() for k in tags.keys())

            elif isinstance(audio, MP4) or ext in (".m4a", ".mp4", ".aac"):
                info["artist"] = safe_str(tags.get("\xa9ART"))
                info["title"] = safe_str(tags.get("\xa9nam"))
                info["album"] = safe_str(tags.get("\xa9alb"))
                info["album_artist"] = safe_str(tags.get("aART"))
                info["genre"] = safe_str(tags.get("\xa9gen"))
                info["year"] = safe_str(tags.get("\xa9day"))
                info["bpm"] = safe_str(tags.get("tmpo"))
                info["comment"] = safe_str(tags.get("\xa9cmt"))
                info["grouping"] = safe_str(tags.get("\xa9grp"))
                info["composer"] = safe_str(tags.get("\xa9wrt"))
                key_val = ""
                for k, v in tags.items():
                    if "key" in k.lower():
                        if isinstance(v, list) and v and isinstance(v[0], bytes):
                            key_val = v[0].decode("utf-8", errors="ignore")
                        else:
                            key_val = safe_str(v)
                    if "serato" in k.lower():
                        info["has_serato_geob"] = True
                info["key"] = key_val
                covr = tags.get("covr")
                if covr:
                    info["has_cover"] = True
                    info["cover_count"] = len(covr)
                    info["cover_mime"] = ["mp4-covr"] * len(covr)
            else:
                for field, keys in [
                    ("artist", ["artist", "TPE1"]),
                    ("title", ["title", "TIT2"]),
                    ("album", ["album", "TALB"]),
                    ("genre", ["genre", "TCON"]),
                    ("year", ["date", "year", "TDRC", "TYER"]),
                    ("bpm", ["bpm", "TBPM"]),
                    ("key", ["initialkey", "key", "TKEY"]),
                    ("comment", ["comment", "COMM"]),
                    ("grouping", ["grouping", "TIT1"]),
                ]:
                    for k in keys:
                        if k in tags:
                            info[field] = safe_str(tags[k])
                            break
                if isinstance(audio, FLAC) and audio.pictures:
                    info["has_cover"] = True
                    info["cover_count"] = len(audio.pictures)
                    info["cover_mime"] = [p.mime for p in audio.pictures]
                elif hasattr(tags, "keys"):
                    apics = [v for k, v in tags.items() if str(k).startswith("APIC")]
                    if apics:
                        info["has_cover"] = True
                        info["cover_count"] = len(apics)

        info["cd_status"] = detect_cd_status(info["filename"], info["title"])
        info["effective_bpm"] = extract_effective_bpm(info["bpm"], info["comment"], info["filename"])
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"

    return info


def audio_stream_md5(path: Path) -> str:
    cmd = [FFMPEG_BIN, "-v", "error", "-i", str(path), "-map", "0:a:0", "-c:a", "copy", "-f", "md5", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode == 0 and "MD5=" in res.stdout:
        return res.stdout.strip().split("MD5=")[-1]
    return f"ERR:{res.stderr[:80]}"


def pcm_window_envelope(path: Path, start_s: float, dur_s: float, buckets: int = 30) -> List[float]:
    cmd = [
        FFMPEG_BIN, "-v", "error",
        "-ss", f"{max(0.0, start_s):.2f}",
        "-t", f"{dur_s:.2f}",
        "-i", str(path),
        "-ac", "1", "-ar", "4000", "-f", "s16le", "-",
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0 or len(res.stdout) < buckets * 4:
        return []
    samples = struct.unpack(f"<{len(res.stdout) // 2}h", res.stdout)
    step = len(samples) // buckets
    if step == 0:
        return []
    vals = []
    for i in range(buckets):
        chunk = samples[i * step:(i + 1) * step]
        rms = (sum(x * x for x in chunk) / len(chunk)) ** 0.5
        vals.append(rms)
    mx = max(vals) or 1.0
    return [round(v / mx, 4) for v in vals]


def compare_envelopes_3win(path_a: Path, dur_a: float, path_b: Path, dur_b: float) -> Dict[str, Optional[float]]:
    """Compare start (0-15s), mid (center 20s), and end (last 15s) normalized RMS envelopes."""
    min_dur = min(dur_a or 0.0, dur_b or 0.0)
    if min_dur < 16.0:
        return {"start_mae": None, "mid_mae": None, "end_mae": None, "max_mae": None}

    def mae(u: List[float], v: List[float]) -> Optional[float]:
        if not u or not v or len(u) != len(v):
            return None
        return round(sum(abs(x - y) for x, y in zip(u, v)) / len(u), 4)

    s_mae = mae(pcm_window_envelope(path_a, 0.0, 15.0), pcm_window_envelope(path_b, 0.0, 15.0))
    mid_start = max(0.0, (min_dur / 2.0) - 10.0)
    m_mae = mae(pcm_window_envelope(path_a, mid_start, 20.0), pcm_window_envelope(path_b, mid_start, 20.0))
    e_mae = mae(
        pcm_window_envelope(path_a, max(0.0, dur_a - 15.0), 15.0),
        pcm_window_envelope(path_b, max(0.0, dur_b - 15.0), 15.0),
    )
    vals = [x for x in (s_mae, m_mae, e_mae) if x is not None]
    return {
        "start_mae": s_mae,
        "mid_mae": m_mae,
        "end_mae": e_mae,
        "max_mae": max(vals) if vals else None,
    }


def walk_target_files(target_dir: Path) -> Tuple[List[Path], List[Dict[str, Any]]]:
    """Walk target_dir safely, pruning hidden and OS-system directories."""
    audio_files: List[Path] = []
    non_audio: List[Dict[str, Any]] = []
    for root, dirs, files in os.walk(target_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS)
        root_p = Path(root)
        for fn in sorted(files):
            p = root_p / fn
            rel = p.relative_to(target_dir).as_posix()
            if fn.startswith("."):
                non_audio.append({"filename": fn, "rel_path": rel, "reason": "hidden"})
            elif p.suffix.lower() in AUDIO_EXTS:
                audio_files.append(p)
            else:
                non_audio.append({"filename": fn, "rel_path": rel, "reason": "non_audio"})
    return audio_files, non_audio


def main() -> None:
    global FFMPEG_BIN

    parser = argparse.ArgumentParser(
        description="DJ Open Format Music Curator — Read-only metadata & forensic audio audit."
    )
    parser.add_argument("--target", required=True, help="Directory containing the music collection to audit.")
    parser.add_argument("--out", required=True, help="Output directory for inventory_raw.json and audit_forensics.json (outside --target).")
    parser.add_argument("--workers", type=int, default=6, help="Parallel worker threads for FFmpeg scans (default: 6).")
    parser.add_argument("--skip-md5", action="store_true", help="Skip full-library audio MD5 scan (not recommended).")
    args = parser.parse_args()

    t0 = time.time()
    target_dir = Path(os.path.expandvars(args.target)).expanduser().resolve()
    out_dir = Path(os.path.expandvars(args.out)).expanduser().resolve()

    if not target_dir.is_dir():
        raise SystemExit(f"Target directory does not exist: {target_dir}")

    if out_dir.is_relative_to(target_dir):
        rel_out = out_dir.relative_to(target_dir)
        if not rel_out.parts or not rel_out.parts[0].startswith("."):
            raise SystemExit(
                f"REFUSED: --out ({out_dir}) must be OUTSIDE --target ({target_dir}) "
                "to avoid polluting the music library."
            )

    found_ffmpeg = find_ffmpeg()
    if found_ffmpeg:
        FFMPEG_BIN = found_ffmpeg
    elif not args.skip_md5:
        raise SystemExit(
            "ERROR: 'ffmpeg' was not found in PATH or standard install locations.\n"
            "Install FFmpeg (macOS: brew install ffmpeg | Linux: sudo apt install ffmpeg | Windows: winget install Gyan.FFmpeg)\n"
            "or re-run with --skip-md5 (not recommended)."
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    workers = max(1, args.workers)

    audio_files, non_audio = walk_target_files(target_dir)

    print(f"Scanning {len(audio_files)} audio files in {target_dir} (read-only)...")
    tracks: List[Dict[str, Any]] = []
    for idx, p in enumerate(audio_files, 1):
        rec = extract_tags(p, target_dir)
        rec["id"] = idx
        tracks.append(rec)

    # Full-library audio stream MD5 scan
    md5_groups: List[Dict[str, Any]] = []
    if not args.skip_md5 and audio_files:
        print(f"Running full-library compressed audio MD5 scan ({workers} workers)...")
        with ThreadPoolExecutor(max_workers=workers) as ex:
            hashes = list(ex.map(audio_stream_md5, audio_files))
        by_md5: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for tr, h in zip(tracks, hashes):
            tr["audio_md5"] = h
            if not h.startswith("ERR:"):
                by_md5[h].append(tr)
        for h, grp in sorted(by_md5.items()):
            if len(grp) > 1:
                cds = {x["cd_status"] for x in grp}
                md5_groups.append({
                    "audio_md5": h,
                    "is_clean_dirty_pair": ("CLEAN" in cds and "DIRTY" in cds),
                    "files": [x["rel_path"] for x in grp],
                })

    # Candidate pairing: exact vkey + same normalized base title & duration (<= 1.5s)
    vgroups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    dur_title_groups: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    for t in tracks:
        vgroups[t["vkey"]].append(t)
        fn_clean = re.sub(AUDIO_EXT_RE, "", t["filename"], flags=re.I)
        parts = re.split(r"\s+-\s+", fn_clean, maxsplit=1)
        rest = parts[1] if len(parts) == 2 else t["title"]
        base_title = re.split(r"[\(\[]", rest)[0]
        nt = norm_text(base_title, drop_connectors=True)
        if len(nt) >= 4 and t["duration"]:
            dur_title_groups[(nt[:22], int(round(t["duration"] / 2.0)))].append(t)

    cand_pairs: Dict[Tuple[int, int], Dict[str, Any]] = {}

    def add_pair(a: Dict[str, Any], b: Dict[str, Any], reason: str) -> None:
        if a["id"] == b["id"]:
            return
        pid = (min(a["id"], b["id"]), max(a["id"], b["id"]))
        if pid not in cand_pairs:
            cand_pairs[pid] = {"a": a, "b": b, "reasons": set()}
        cand_pairs[pid]["reasons"].add(reason)

    for items in vgroups.values():
        if len(items) > 1:
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    add_pair(items[i], items[j], "EXACT_VKEY")

    for items in dur_title_groups.values():
        if 1 < len(items) <= 12:
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    a, b = items[i], items[j]
                    if abs((a["duration"] or 0) - (b["duration"] or 0)) <= 1.5:
                        if a["hints"]["standalone_instrumental"] != b["hints"]["standalone_instrumental"]:
                            continue
                        if a["hints"]["standalone_acapella"] != b["hints"]["standalone_acapella"]:
                            continue
                        aa, ab = norm_text(a["artist"], True), norm_text(b["artist"], True)
                        wa, wb = set(aa.split()), set(ab.split())
                        if wa & wb or (aa[:4] and aa[:4] == ab[:4]):
                            add_pair(a, b, "SAME_TITLE_DUR")

    exact_cd_pairs: List[Dict[str, Any]] = []
    fuzzy_cd_pairs: List[Dict[str, Any]] = []
    unmarked_clean_pairs: List[Dict[str, Any]] = []
    near_dup_envelope_checks: List[Dict[str, Any]] = []

    can_run_envelope = bool(found_ffmpeg)

    for info in cand_pairs.values():
        a, b = info["a"], info["b"]
        dur_diff = round(abs((a["duration"] or 0.0) - (b["duration"] or 0.0)), 2)
        same_md5 = bool(a.get("audio_md5") and a.get("audio_md5") == b.get("audio_md5") and not str(a.get("audio_md5")).startswith("ERR:"))
        cds = {a["cd_status"], b["cd_status"]}
        entry: Dict[str, Any] = {
            "a": a["rel_path"],
            "b": b["rel_path"],
            "a_cd": a["cd_status"],
            "b_cd": b["cd_status"],
            "dur_a": a["duration"],
            "dur_b": b["duration"],
            "dur_diff": dur_diff,
            "same_audio_md5": same_md5,
            "reasons": sorted(info["reasons"]),
        }
        if cds == {"DIRTY", "CLEAN"}:
            if "EXACT_VKEY" in info["reasons"]:
                exact_cd_pairs.append(entry)
            else:
                if can_run_envelope:
                    entry["envelope_3win"] = compare_envelopes_3win(
                        target_dir / a["rel_path"], a["duration"] or 0.0,
                        target_dir / b["rel_path"], b["duration"] or 0.0,
                    )
                fuzzy_cd_pairs.append(entry)
        elif cds == {"UNMARKED", "CLEAN"}:
            if dur_diff <= 1.5 and not same_md5 and can_run_envelope:
                entry["envelope_3win"] = compare_envelopes_3win(
                    target_dir / a["rel_path"], a["duration"] or 0.0,
                    target_dir / b["rel_path"], b["duration"] or 0.0,
                )
            unmarked_clean_pairs.append(entry)
        elif not same_md5 and dur_diff <= 1.5 and can_run_envelope:
            env = compare_envelopes_3win(
                target_dir / a["rel_path"], a["duration"] or 0.0,
                target_dir / b["rel_path"], b["duration"] or 0.0,
            )
            entry["envelope_3win"] = env
            entry["confirmed_reencoded_dup"] = bool(env["max_mae"] is not None and env["max_mae"] <= 0.02)
            near_dup_envelope_checks.append(entry)

    summary = {
        "audited_at": datetime.now().isoformat(timespec="seconds"),
        "target_dir": str(target_dir),
        "elapsed_seconds": round(time.time() - t0, 1),
        "total_audio_files": len(tracks),
        "non_audio_or_hidden_files": len(non_audio),
        "extensions": dict(Counter(t["ext"] for t in tracks)),
        "read_errors": sum(1 for t in tracks if t["error"]),
        "with_embedded_cover": sum(1 for t in tracks if t["has_cover"]),
        "with_serato_geob": sum(1 for t in tracks if t["has_serato_geob"]),
        "missing_artist": sum(1 for t in tracks if not t["artist"]),
        "missing_title": sum(1 for t in tracks if not t["title"]),
        "missing_genre": sum(1 for t in tracks if not t["genre"]),
        "missing_bpm_tag": sum(1 for t in tracks if not t["bpm"]),
        "missing_year": sum(1 for t in tracks if not t["year"]),
        "cd_counts": dict(Counter(t["cd_status"] for t in tracks)),
        "bit_identical_md5_groups": len(md5_groups),
        "exact_cd_pairs": len(exact_cd_pairs),
        "fuzzy_cd_pairs": len(fuzzy_cd_pairs),
        "unmarked_clean_pairs": len(unmarked_clean_pairs),
        "confirmed_reencoded_dup_pairs": sum(1 for x in near_dup_envelope_checks if x["confirmed_reencoded_dup"]),
    }

    inv_path = out_dir / "inventory_raw.json"
    with open(inv_path, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "non_audio": non_audio, "tracks": tracks}, f, ensure_ascii=False, indent=2)

    for_path = out_dir / "audit_forensics.json"
    with open(for_path, "w", encoding="utf-8") as f:
        json.dump({
            "summary": summary,
            "md5_duplicate_groups": md5_groups,
            "exact_cd_pairs": exact_cd_pairs,
            "fuzzy_cd_pairs": fuzzy_cd_pairs,
            "unmarked_clean_pairs": unmarked_clean_pairs,
            "near_dup_envelope_checks": near_dup_envelope_checks,
        }, f, ensure_ascii=False, indent=2)

    print("\n=== AUDIT SUMMARY (READ-ONLY) ===")
    for k, v in summary.items():
        print(f"  {k:32s}: {v}")
    print(f"\nSaved:\n  - {inv_path}\n  - {for_path}")


if __name__ == "__main__":
    main()
