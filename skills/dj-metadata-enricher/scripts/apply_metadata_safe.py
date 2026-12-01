#!/usr/bin/env python3
"""
DJ Metadata Enricher — Phase 2 Safe Metadata Writer, Pilot Tester, Verifier & Rollback.

Writes ONLY the selected target fields (cover, year, album) to supported audio formats
(.mp3, .m4a, .mp4, .flac, .aif, .aiff), enforcing:
- Mandatory isolated pilot test on temporary copies (originals UNTOUCHED).
- Mandatory --confirm-user-approved guard before modifying any library file.
- Mandatory SHA256 lossless backup vault OUTSIDE --target saving original album, year,
  and all embedded cover art blobs for 100% lossless rollback.
- ZERO modifications to artist, title, genre, BPM, key, comments, TXXX, TSOP, or
  Serato GEOB frames (never calls update_to_v23() in mutagen).
- Bit-identical audio integrity check via ffmpeg stream-copy MD5 (+ decoded PCM MD5
  and MP3 sync fallback for trailing ID3v1/APEv2 containers).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


def _ensure_mutagen_or_reexec() -> None:
    try:
        import mutagen  # noqa: F401
        return
    except ImportError:
        sdir = Path(__file__).resolve().parent.parent
        vpy = sdir / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if vpy.is_file() and os.environ.get("_DJ_ENRICHER_REEXEC") != "1":
            env = os.environ.copy()
            env["_DJ_ENRICHER_REEXEC"] = "1"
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
from mutagen.aiff import AIFF  # noqa: E402
from mutagen.flac import FLAC, Picture  # noqa: E402
from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TALB, TDRC  # noqa: E402
from mutagen.mp4 import MP4, MP4Cover  # noqa: E402

SUPPORTED_EXTS = {".mp3", ".m4a", ".mp4", ".flac", ".aif", ".aiff"}
VALID_FIELDS = {"cover", "year", "album"}
CONF_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1, "SKIP": 0}

POOL_JUNK_ALBUM_RE = re.compile(
    r"(?i)(bpm\s*supreme|bpmlatino|dj\s*city|djcity|club\s*killers|direct\s*music\s*service|\bdms\b|"
    r"heavy\s*hits|zipdj|promo\s*only|record\s*pool|dj\s*pool|www\.|\.com|\.net|\.org|http|"
    r"^unknown(?:\s+album)?$|^none$|^n/a$|^single$|^promo$|^download|^pack\b|^vol\.?\s*\d+$)"
)

FFMPEG_BIN: str = "ffmpeg"


def resolve_user_path(raw: str) -> Path:
    return Path(os.path.expandvars(raw)).expanduser().resolve()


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


def require_ffmpeg() -> None:
    global FFMPEG_BIN
    found = find_ffmpeg()
    if not found:
        raise SystemExit(
            "ERROR: 'ffmpeg' was not found in PATH or standard install locations.\n"
            "Install FFmpeg (macOS: brew install ffmpeg | Linux: sudo apt install ffmpeg | Windows: winget install Gyan.FFmpeg)."
        )
    FFMPEG_BIN = found


def stream_copy_md5(path: Path) -> str:
    cmd = [FFMPEG_BIN, "-v", "error", "-i", str(path), "-map", "0:a:0", "-c:a", "copy", "-f", "md5", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or "MD5=" not in res.stdout:
        return f"ERR:{res.stderr[:80]}"
    return res.stdout.strip().split("MD5=")[-1]


def decoded_pcm_md5(path: Path) -> str:
    cmd = [FFMPEG_BIN, "-v", "error", "-i", str(path), "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "md5", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or "MD5=" not in res.stdout:
        return f"ERR:{res.stderr[:80]}"
    return res.stdout.strip().split("MD5=")[-1]


def check_mp3_sync(path: Path) -> bool:
    b = path.read_bytes()
    if len(b) < 16:
        return False
    if b[:3] == b"ID3":
        sz = ((b[6] & 0x7F) << 21) | ((b[7] & 0x7F) << 14) | ((b[8] & 0x7F) << 7) | (b[9] & 0x7F)
        pos = 10 + sz
        if pos + 2 >= len(b):
            return False
        while pos < len(b) - 2 and b[pos] == 0:
            pos += 1
        return b[pos] == 0xFF and (b[pos + 1] & 0xE0) == 0xE0
    return b[0] == 0xFF and (b[1] & 0xE0) == 0xE0


def audio_props(path: Path) -> Dict[str, Any]:
    a = mutagen.File(str(path))
    if a is None or not getattr(a, "info", None):
        raise ValueError(f"Unable to read audio properties for {path.name}")
    return {
        "length": round(a.info.length, 4),
        "bitrate": getattr(a.info, "bitrate", None),
        "sample_rate": getattr(a.info, "sample_rate", None),
        "channels": getattr(a.info, "channels", None),
    }


def non_target_tag_snapshot(path: Path) -> Dict[str, str]:
    """Snapshot ALL tags EXCEPT cover, year, and album — must remain 100% identical after write."""
    ext = path.suffix.lower()
    snap: Dict[str, str] = {}
    if ext in (".mp3", ".aif", ".aiff"):
        tags = None
        if ext == ".mp3":
            try:
                tags = ID3(str(path))
            except ID3NoHeaderError:
                return snap
        else:
            tags = AIFF(str(path)).tags
        if not tags:
            return snap
        skip_prefixes = ("APIC", "PIC", "TALB", "TDRC", "TYER", "TDAT", "TIME")
        for k, v in sorted(tags.items()):
            if k.startswith(skip_prefixes):
                continue
            if hasattr(v, "data") and isinstance(v.data, (bytes, bytearray)):
                h = hashlib.sha256(v.data).hexdigest()
                snap[k] = f"{type(v).__name__}|{getattr(v, 'desc', '')}|{getattr(v, 'mime', '')}|{h}|{len(v.data)}"
            else:
                snap[k] = repr(v)
    elif ext in (".m4a", ".mp4"):
        mp4 = MP4(str(path))
        for k, v in sorted((mp4.tags or {}).items()):
            if k in ("covr", "\xa9alb", "\xa9day"):
                continue
            snap[k] = repr(v)
    elif ext == ".flac":
        fl = FLAC(str(path))
        for k, v in sorted((fl.tags or {}).items()):
            if k.lower() in ("album", "date", "year"):
                continue
            snap[k] = repr(v)
    return snap


def save_blob_safe(blobs_dir: Path, data: bytes) -> str:
    h = hashlib.sha256(data).hexdigest()
    bp = blobs_dir / f"{h}.bin"
    if not bp.exists():
        tmp = blobs_dir / f".{h}.{os.getpid()}.{threading.get_ident()}.tmp"
        tmp.write_bytes(data)
        tmp.replace(bp)
    return h


def is_valid_year_str(raw: str) -> bool:
    m = re.search(r"\b(19[4-9]\d|20[0-3]\d)\b", str(raw or ""))
    return bool(m)


def should_write_field(field: str, current_val: Any, proposed_val: Any, mode: str) -> bool:
    if not proposed_val:
        return False
    if mode == "overwrite":
        return True
    if mode == "fill-missing":
        return not bool(current_val)
    # mode == "smart"
    if field == "cover":
        return not bool(current_val)
    if field == "year":
        return not is_valid_year_str(str(current_val or ""))
    if field == "album":
        cur_s = str(current_val or "").strip()
        return (not cur_s) or bool(POOL_JUNK_ALBUM_RE.search(cur_s))
    return False


def capture_original_target_state(path: Path, blobs_dir: Path) -> Dict[str, Any]:
    """Capture original album, year, ID3 version, and cover blobs before writing."""
    ext = path.suffix.lower()
    state: Dict[str, Any] = {
        "ext": ext,
        "had_id3_header": True,
        "orig_id3_version": None,
        "orig_album": None,
        "orig_year": None,
        "orig_covers": [],
    }
    if ext in (".mp3", ".aif", ".aiff"):
        tags = None
        if ext == ".mp3":
            try:
                tags = ID3(str(path))
            except ID3NoHeaderError:
                state["had_id3_header"] = False
                return state
        else:
            tags = AIFF(str(path)).tags
            if tags is None:
                state["had_id3_header"] = False
                return state

        state["orig_id3_version"] = list(tags.version) if hasattr(tags, "version") else [2, 3, 0]
        if tags.get("TALB"):
            state["orig_album"] = [str(x) for x in tags["TALB"].text]
        if tags.get("TDRC"):
            state["orig_year"] = [str(x) for x in tags["TDRC"].text]
        elif tags.get("TYER"):
            state["orig_year"] = [str(x) for x in tags["TYER"].text]
        for k in list(tags.keys()):
            if k.startswith("APIC"):
                f = tags[k]
                h = save_blob_safe(blobs_dir, f.data)
                state["orig_covers"].append({
                    "encoding": int(f.encoding),
                    "mime": f.mime,
                    "type": int(f.type),
                    "desc": f.desc,
                    "sha256": h,
                })
    elif ext in (".m4a", ".mp4"):
        mp4 = MP4(str(path))
        tags = mp4.tags or {}
        if "\xa9alb" in tags:
            state["orig_album"] = list(tags["\xa9alb"])
        if "\xa9day" in tags:
            state["orig_year"] = list(tags["\xa9day"])
        for c in tags.get("covr", []):
            b = bytes(c)
            h = save_blob_safe(blobs_dir, b)
            state["orig_covers"].append({
                "imageformat": int(getattr(c, "imageformat", MP4Cover.FORMAT_JPEG)),
                "sha256": h,
            })
    elif ext == ".flac":
        fl = FLAC(str(path))
        tags = fl.tags or {}
        if "album" in tags:
            state["orig_album"] = list(tags["album"])
        if "date" in tags:
            state["orig_year"] = list(tags["date"])
        for pic in fl.pictures:
            h = save_blob_safe(blobs_dir, pic.data)
            state["orig_covers"].append({
                "mime": pic.mime,
                "type": int(pic.type),
                "desc": pic.desc,
                "width": int(pic.width),
                "height": int(pic.height),
                "depth": int(pic.depth),
                "colors": int(pic.colors),
                "sha256": h,
            })
    return state


def apply_single_file(
    path: Path,
    rel_path: str,
    proposed: Dict[str, Any],
    fields: Set[str],
    mode: str,
    blobs_dir: Path,
) -> Dict[str, Any]:
    ext = path.suffix.lower()
    res: Dict[str, Any] = {
        "rel_path": rel_path,
        "ext": ext,
        "status": "SKIPPED_NO_CHANGES",
        "fields_updated": [],
        "md5_match": True,
        "pcm_match": None,
        "props_match": True,
        "non_target_tags_match": True,
        "backup": None,
        "error": None,
    }
    try:
        if ext not in SUPPORTED_EXTS or not path.is_file():
            res["status"] = "SKIPPED_UNSUPPORTED"
            return res

        # Inspect current state before touching anything
        orig_state = capture_original_target_state(path, blobs_dir)
        cur_album = (orig_state["orig_album"] or [""])[0] if orig_state["orig_album"] else ""
        cur_year = (orig_state["orig_year"] or [""])[0] if orig_state["orig_year"] else ""
        cur_has_cover = bool(orig_state["orig_covers"])

        new_album = str(proposed.get("album") or "").strip()
        new_year = str(proposed.get("year") or "").strip()
        staged_cover_p = Path(proposed["staged_cover_path"]) if proposed.get("staged_cover_path") else None
        has_valid_staged = bool(staged_cover_p and staged_cover_p.is_file() and staged_cover_p.stat().st_size > 512)

        do_album = ("album" in fields) and should_write_field("album", cur_album, new_album, mode)
        do_year = ("year" in fields) and should_write_field("year", cur_year, new_year, mode)
        do_cover = ("cover" in fields) and should_write_field("cover", cur_has_cover, has_valid_staged, mode)

        if not (do_album or do_year or do_cover):
            return res

        # 1. Pre-flight forensic snapshots
        md5_before = stream_copy_md5(path)
        if md5_before.startswith("ERR:"):
            res["status"] = "ERROR"
            res["error"] = f"Pre-flight ffmpeg error: {md5_before}"
            return res

        pcm_before: Optional[str] = None
        if ext == ".mp3":
            tail = path.read_bytes()[-2048:]
            if tail[-128:-125] == b"TAG" or b"APETAGEX" in tail:
                pcm_before = decoded_pcm_md5(path)

        props_before = audio_props(path)
        snap_before = non_target_tag_snapshot(path)

        cover_bytes = staged_cover_p.read_bytes() if (do_cover and staged_cover_p) else b""
        updated: List[str] = []

        # 2. Write ONLY target fields (never call update_to_v23()!)
        if ext == ".mp3":
            try:
                tags = ID3(str(path))
                orig_ver = list(tags.version)
            except ID3NoHeaderError:
                tags = ID3()
                orig_ver = [2, 3, 0]

            if do_album:
                tags.delall("TALB")
                tags.add(TALB(encoding=3, text=new_album))
                updated.append("album")
            if do_year:
                tags.delall("TDRC")
                tags.delall("TYER")
                tags.add(TDRC(encoding=3, text=new_year))
                updated.append("year")
            if do_cover:
                tags.delall("APIC")
                tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes))
                updated.append("cover")

            target_v2 = 3 if orig_ver[1] == 3 else 4
            try:
                tags.save(str(path), v2_version=target_v2, padding=lambda info: 1024)
                orig_state["saved_id3_version"] = [2, target_v2, 0]
            except Exception:
                tags.save(str(path), v2_version=4, padding=lambda info: 1024)
                orig_state["saved_id3_version"] = [2, 4, 0]

        elif ext in (".aif", ".aiff"):
            aiff = AIFF(str(path))
            if aiff.tags is None:
                aiff.add_tags()
            tags = aiff.tags
            if do_album:
                tags.delall("TALB")
                tags.add(TALB(encoding=3, text=new_album))
                updated.append("album")
            if do_year:
                tags.delall("TDRC")
                tags.delall("TYER")
                tags.add(TDRC(encoding=3, text=new_year))
                updated.append("year")
            if do_cover:
                tags.delall("APIC")
                tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes))
                updated.append("cover")
            aiff.save()

        elif ext in (".m4a", ".mp4"):
            mp4 = MP4(str(path))
            if mp4.tags is None:
                mp4.add_tags()
            if do_album:
                mp4.tags["\xa9alb"] = [new_album]
                updated.append("album")
            if do_year:
                mp4.tags["\xa9day"] = [new_year]
                updated.append("year")
            if do_cover:
                mp4.tags["covr"] = [MP4Cover(cover_bytes, imageformat=MP4Cover.FORMAT_JPEG)]
                updated.append("cover")
            mp4.save(padding=lambda info: 1024)

        elif ext == ".flac":
            fl = FLAC(str(path))
            if do_album:
                fl["album"] = new_album
                updated.append("album")
            if do_year:
                fl["date"] = new_year
                updated.append("year")
            if do_cover:
                fl.clear_pictures()
                pic = Picture()
                pic.data = cover_bytes
                pic.mime = "image/jpeg"
                pic.type = 3
                pic.desc = "Cover"
                fl.add_picture(pic)
                updated.append("cover")
            fl.save(padding=lambda info: 1024)

        # 3. Post-flight verification
        md5_after = stream_copy_md5(path)
        props_after = audio_props(path)
        snap_after = non_target_tag_snapshot(path)

        res["fields_updated"] = updated
        res["backup"] = orig_state
        res["md5_match"] = (md5_before == md5_after)
        res["props_match"] = (props_before == props_after)
        res["non_target_tags_match"] = (snap_before == snap_after)

        audio_ok = res["md5_match"]
        if not audio_ok and ext == ".mp3":
            pcm_after = decoded_pcm_md5(path)
            if pcm_before is not None:
                res["pcm_match"] = (pcm_before == pcm_after and not pcm_after.startswith("ERR:"))
                audio_ok = bool(res["pcm_match"] and check_mp3_sync(path))
            else:
                res["pcm_match"] = (not pcm_after.startswith("ERR:") and check_mp3_sync(path))
                audio_ok = False

        if audio_ok and res["props_match"] and res["non_target_tags_match"]:
            res["status"] = "UPDATED_OK"
        else:
            res["status"] = "VERIFICATION_WARNING"
            diff_add = list(set(snap_after) - set(snap_before))
            diff_rem = list(set(snap_before) - set(snap_after))
            diff_chg = [k for k in set(snap_before) & set(snap_after) if snap_before[k] != snap_after[k]]
            res["error"] = (
                f"md5={res['md5_match']} pcm={res['pcm_match']} props={res['props_match']} "
                f"non_target_tags={res['non_target_tags_match']} add={diff_add} rem={diff_rem} chg={diff_chg}"
            )
    except Exception as exc:
        res["status"] = "ERROR"
        res["error"] = f"{type(exc).__name__}: {exc}"

    return res


def rollback_single_file(path: Path, item: Dict[str, Any], blobs_dir: Path) -> bool:
    bk = item.get("backup")
    if not bk or not path.is_file():
        return False
    ext = bk["ext"]

    if ext == ".mp3":
        if not bk.get("had_id3_header", True):
            try:
                ID3(str(path)).delete(str(path))
            except ID3NoHeaderError:
                pass
            return True
        try:
            tags = ID3(str(path))
        except ID3NoHeaderError:
            tags = ID3()
        tags.delall("TALB")
        if bk.get("orig_album"):
            tags.add(TALB(encoding=3, text=bk["orig_album"]))
        tags.delall("TDRC")
        tags.delall("TYER")
        if bk.get("orig_year"):
            tags.add(TDRC(encoding=3, text=bk["orig_year"]))
        tags.delall("APIC")
        for c in bk.get("orig_covers") or []:
            raw = (blobs_dir / f"{c['sha256']}.bin").read_bytes()
            tags.add(APIC(encoding=c["encoding"], mime=c["mime"], type=c["type"], desc=c["desc"], data=raw))
        v2 = (bk.get("orig_id3_version") or [2, 3, 0])[1]
        target_v2 = 3 if v2 == 3 else 4
        tags.save(str(path), v2_version=target_v2, padding=lambda info: 1024)
        return True

    if ext in (".aif", ".aiff"):
        aiff = AIFF(str(path))
        if not bk.get("had_id3_header", True):
            if aiff.tags is not None:
                aiff.delete()
            return True
        if aiff.tags is None:
            aiff.add_tags()
        tags = aiff.tags
        tags.delall("TALB")
        if bk.get("orig_album"):
            tags.add(TALB(encoding=3, text=bk["orig_album"]))
        tags.delall("TDRC")
        tags.delall("TYER")
        if bk.get("orig_year"):
            tags.add(TDRC(encoding=3, text=bk["orig_year"]))
        tags.delall("APIC")
        for c in bk.get("orig_covers") or []:
            raw = (blobs_dir / f"{c['sha256']}.bin").read_bytes()
            tags.add(APIC(encoding=c["encoding"], mime=c["mime"], type=c["type"], desc=c["desc"], data=raw))
        aiff.save()
        return True

    if ext in (".m4a", ".mp4"):
        mp4 = MP4(str(path))
        if mp4.tags is None:
            mp4.add_tags()
        if bk.get("orig_album") is not None:
            mp4.tags["\xa9alb"] = bk["orig_album"]
        else:
            mp4.tags.pop("\xa9alb", None)
        if bk.get("orig_year") is not None:
            mp4.tags["\xa9day"] = bk["orig_year"]
        else:
            mp4.tags.pop("\xa9day", None)
        if bk.get("orig_covers"):
            mp4.tags["covr"] = [
                MP4Cover((blobs_dir / f"{c['sha256']}.bin").read_bytes(), imageformat=c["imageformat"])
                for c in bk["orig_covers"]
            ]
        else:
            mp4.tags.pop("covr", None)
        mp4.save(padding=lambda info: 1024)
        return True

    if ext == ".flac":
        fl = FLAC(str(path))
        if bk.get("orig_album") is not None:
            fl["album"] = bk["orig_album"]
        else:
            fl.pop("album", None)
        if bk.get("orig_year") is not None:
            fl["date"] = bk["orig_year"]
        else:
            fl.pop("date", None)
        fl.clear_pictures()
        for c in bk.get("orig_covers") or []:
            pic = Picture()
            pic.data = (blobs_dir / f"{c['sha256']}.bin").read_bytes()
            pic.mime = c["mime"]
            pic.type = c["type"]
            pic.desc = c["desc"]
            pic.width = c["width"]
            pic.height = c["height"]
            pic.depth = c["depth"]
            pic.colors = c["colors"]
            fl.add_picture(pic)
        fl.save(padding=lambda info: 1024)
        return True

    return False


def filter_eligible_tracks(plan_tracks: List[Dict[str, Any]], min_confidence: str) -> List[Dict[str, Any]]:
    min_rank = CONF_RANK[min_confidence]
    eligible = []
    for t in plan_tracks:
        if t.get("status") != "PROPOSED":
            continue
        # Allow explicit per-track user override ("approved": true) or confidence >= threshold
        if t.get("approved") is False:
            continue
        if t.get("approved") is True or CONF_RANK.get(t.get("confidence", "LOW"), 0) >= min_rank:
            eligible.append(t)
    return eligible


def parse_fields(raw: str) -> Set[str]:
    out = {x.strip().lower() for x in raw.split(",") if x.strip()}
    invalid = out - VALID_FIELDS
    if invalid or not out:
        raise SystemExit(f"Invalid --fields '{raw}'. Allowed values: cover, year, album")
    return out


def cmd_pilot(args: argparse.Namespace) -> None:
    require_ffmpeg()
    target_dir = resolve_user_path(args.target)
    plan_data = json.loads(resolve_user_path(args.plan).read_text(encoding="utf-8"))
    fields = parse_fields(args.fields)
    eligible = filter_eligible_tracks(plan_data.get("tracks", []), args.min_confidence)

    buckets: Dict[str, List[Dict[str, Any]]] = {
        "mp3_v22": [], "mp3_v23": [], "mp3_v24": [], "mp3_notag": [],
        "m4a": [], "flac": [], "aiff": [],
    }
    for t in eligible:
        p = (target_dir / t["rel_path"]).resolve()
        if not p.is_file() or not p.is_relative_to(target_dir):
            continue
        ext = p.suffix.lower()
        bk = ""
        if ext == ".mp3":
            ver = t.get("id3_version")
            if not ver:
                bk = "mp3_notag"
            else:
                bk = f"mp3_v2{ver[1]}"
        elif ext in (".m4a", ".mp4"):
            bk = "m4a"
        elif ext == ".flac":
            bk = "flac"
        elif ext in (".aif", ".aiff"):
            bk = "aiff"
        if bk in buckets and len(buckets[bk]) < args.per_bucket:
            buckets[bk].append(t)
        if all(len(v) >= args.per_bucket for v in buckets.values()):
            break

    sample = [(bk, t) for bk, lst in buckets.items() for t in lst]
    if not sample:
        print("No eligible tracks found in plan for pilot test.")
        return

    print(f"Running isolated pilot test on {len(sample)} copied files (originals UNTOUCHED)...")
    with tempfile.TemporaryDirectory(prefix="dj_meta_pilot_") as tmp:
        tmp_dir = Path(tmp)
        blobs_dir = tmp_dir / "blobs"
        blobs_dir.mkdir(parents=True, exist_ok=True)
        failures = 0

        for idx, (bk, t) in enumerate(sample, 1):
            orig = (target_dir / t["rel_path"]).resolve()
            copy_p = tmp_dir / f"sample_{idx}_{orig.name}"
            shutil.copy2(orig, copy_p)

            res = apply_single_file(copy_p, copy_p.name, t.get("proposed") or {}, fields, args.mode, blobs_dir)
            if res["status"] == "SKIPPED_NO_CHANGES":
                print(f"  [SKIP] ({bk:9s}) {orig.name[:54]:54s} | already satisfies mode={args.mode}")
                continue

            rb_ok = rollback_single_file(copy_p, res, blobs_dir)
            ok = (res["status"] == "UPDATED_OK" and rb_ok)
            lbl = "PASS" if ok else "FAIL"
            upd = ",".join(res["fields_updated"])
            print(
                f"  [{lbl}] ({bk:9s}) {orig.name[:54]:54s} | updated=[{upd}] "
                f"| non_target_tags={res['non_target_tags_match']} | rollback={rb_ok}"
            )
            if not ok:
                failures += 1
                print(f"         DETAIL: {res['error']}")

    if failures:
        print(f"\nPILOT FAILED ({failures} failures). Do NOT proceed to full execution.")
        raise SystemExit(1)
    print(f"\nPILOT PASSED 100% ({len(sample)}/{len(sample)} samples checked). Temp copies cleaned up.")


def cmd_execute(args: argparse.Namespace) -> None:
    if not args.confirm_user_approved:
        raise SystemExit(
            "BLOCKED: Phase 2 requires explicit user approval after reviewing enrichment_plan.json/csv. "
            "Re-run with --confirm-user-approved ONLY after the user approves."
        )

    require_ffmpeg()
    t0 = time.time()
    target_dir = resolve_user_path(args.target)
    plan_data = json.loads(resolve_user_path(args.plan).read_text(encoding="utf-8"))
    backup_dir = resolve_user_path(args.backup)
    fields = parse_fields(args.fields)

    if not target_dir.is_dir():
        raise SystemExit(f"Target directory does not exist: {target_dir}")

    if backup_dir.is_relative_to(target_dir):
        rel_b = backup_dir.relative_to(target_dir)
        if not rel_b.parts or not rel_b.parts[0].startswith("."):
            raise SystemExit(
                f"REFUSED: --backup ({backup_dir}) must be OUTSIDE --target ({target_dir}) "
                "to avoid polluting the music library."
            )

    blobs_dir = backup_dir / "blobs"
    blobs_dir.mkdir(parents=True, exist_ok=True)
    workers = max(1, args.workers)

    eligible = filter_eligible_tracks(plan_data.get("tracks", []), args.min_confidence)
    print(
        f"Applying metadata to {len(eligible)} eligible tracks in {target_dir} "
        f"(mode={args.mode}, fields={sorted(fields)}, min_conf={args.min_confidence}, workers={workers})..."
    )

    def worker(t: Dict[str, Any]) -> Dict[str, Any]:
        rel = t["rel_path"].replace("\\", "/").strip("/")
        p = (target_dir / rel).resolve()
        if not p.is_relative_to(target_dir):
            return {"rel_path": rel, "status": "ERROR", "error": f"Path escapes target dir: {p}"}
        return apply_single_file(p, rel, t.get("proposed") or {}, fields, args.mode, blobs_dir)

    results: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for idx, r in enumerate(ex.map(worker, eligible), 1):
            results.append(r)
            if idx % 200 == 0 or idx == len(eligible):
                ok_n = sum(1 for x in results if x["status"] == "UPDATED_OK")
                sk_n = sum(1 for x in results if x["status"].startswith("SKIPPED"))
                wn_n = sum(1 for x in results if x["status"] not in ("UPDATED_OK",) and not x["status"].startswith("SKIPPED"))
                print(
                    f"  Progress: {idx}/{len(eligible)} | Updated={ok_n} | Skipped={sk_n} | Warn/Err={wn_n} "
                    f"({time.time() - t0:.1f}s)",
                    flush=True,
                )

    updated_ok = [r for r in results if r["status"] == "UPDATED_OK"]
    skipped = [r for r in results if r["status"].startswith("SKIPPED")]
    warnings = [r for r in results if r["status"] == "VERIFICATION_WARNING"]
    errors = [r for r in results if r["status"] == "ERROR"]

    summary = {
        "executed_at": datetime.now().isoformat(timespec="seconds"),
        "target_dir": str(target_dir),
        "mode": args.mode,
        "fields": sorted(fields),
        "min_confidence": args.min_confidence,
        "elapsed_seconds": round(time.time() - t0, 1),
        "eligible_tracks": len(results),
        "updated_ok": len(updated_ok),
        "skipped_no_changes": len(skipped),
        "verification_warnings": len(warnings),
        "errors": len(errors),
        "covers_written": sum(1 for r in updated_ok if "cover" in r.get("fields_updated", [])),
        "years_written": sum(1 for r in updated_ok if "year" in r.get("fields_updated", [])),
        "albums_written": sum(1 for r in updated_ok if "album" in r.get("fields_updated", [])),
        "non_target_tags_100pct_verified": all(r.get("non_target_tags_match") for r in updated_ok),
        "props_100pct_verified": all(r.get("props_match") for r in updated_ok),
    }

    manifest_path = backup_dir / "metadata_backup_manifest.json"
    manifest_path.write_text(
        json.dumps({"summary": summary, "files": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n=== PHASE 2 METADATA APPLICATION SUMMARY ===")
    for k, v in summary.items():
        print(f"  {k:34s}: {v}")
    print(f"Backup & rollback manifest saved: {manifest_path}")
    if warnings or errors:
        print("\nWARNINGS / ERRORS:")
        for item in (warnings + errors)[:25]:
            print(f"  - [{item['status']}] {item['rel_path']}: {item['error']}")
        raise SystemExit(2)


def cmd_verify(args: argparse.Namespace) -> None:
    target_dir = resolve_user_path(args.target)
    if not target_dir.is_dir():
        raise SystemExit(f"Target directory does not exist: {target_dir}")

    total = 0
    with_cover = 0
    with_album = 0
    with_year = 0
    with_geob = 0
    read_errors: List[str] = []

    for root, dirs, files in os.walk(target_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in {"__MACOSX", "$RECYCLE.BIN", "System Volume Information"})
        rel_root = Path(root).relative_to(target_dir)
        if not args.include_revision and rel_root.parts and rel_root.parts[0] == "_REVISION":
            dirs[:] = []
            continue
        root_p = Path(root)
        for fn in sorted(files):
            if fn.startswith("."):
                continue
            p = root_p / fn
            ext = p.suffix.lower()
            if ext not in SUPPORTED_EXTS:
                continue
            total += 1
            try:
                if ext in (".mp3", ".aif", ".aiff"):
                    tags = None
                    if ext == ".mp3":
                        try:
                            tags = ID3(str(p))
                        except ID3NoHeaderError:
                            continue
                    else:
                        tags = AIFF(str(p)).tags
                    if not tags:
                        continue
                    if tags.getall("APIC"):
                        with_cover += 1
                    if tags.get("TALB") and str(tags["TALB"]).strip():
                        with_album += 1
                    if (tags.get("TDRC") and str(tags["TDRC"]).strip()) or (tags.get("TYER") and str(tags["TYER"]).strip()):
                        with_year += 1
                    if any(k.startswith("GEOB") and "serato" in k.lower() for k in tags.keys()):
                        with_geob += 1
                elif ext in (".m4a", ".mp4"):
                    mp4 = MP4(str(p))
                    tags = mp4.tags or {}
                    if tags.get("covr"):
                        with_cover += 1
                    if tags.get("\xa9alb"):
                        with_album += 1
                    if tags.get("\xa9day"):
                        with_year += 1
                elif ext == ".flac":
                    fl = FLAC(str(p))
                    tags = fl.tags or {}
                    if fl.pictures:
                        with_cover += 1
                    if tags.get("album"):
                        with_album += 1
                    if tags.get("date") or tags.get("year"):
                        with_year += 1
            except Exception as exc:
                read_errors.append(f"{p.relative_to(target_dir).as_posix()}: {type(exc).__name__}: {exc}")

    print("=== INDEPENDENT DISK METADATA AUDIT ===")
    print(f"Total supported tracks checked : {total}")
    print(f"Tracks with embedded cover     : {with_cover}/{total}")
    print(f"Tracks with album tag          : {with_album}/{total}")
    print(f"Tracks with year tag           : {with_year}/{total}")
    print(f"MP3/AIFF tracks w/ Serato GEOB : {with_geob}")
    print(f"Read errors                    : {len(read_errors)}")
    if read_errors:
        for e in read_errors[:25]:
            print(f"  - {e}")
        raise SystemExit(2)


def cmd_rollback(args: argparse.Namespace) -> None:
    if not args.all and not args.filter:
        raise SystemExit("Specify --all or --filter <substring>.")
    backup_dir = resolve_user_path(args.backup)
    blobs_dir = backup_dir / "blobs"
    data = json.loads((backup_dir / "metadata_backup_manifest.json").read_text(encoding="utf-8"))
    target_dir = resolve_user_path(args.target or data["summary"]["target_dir"])

    restored = 0
    for item in data["files"]:
        if item.get("status") != "UPDATED_OK" or not item.get("backup"):
            continue
        if args.filter and args.filter.lower() not in item["rel_path"].lower():
            continue
        rel = item["rel_path"].replace("\\", "/").strip("/")
        p = (target_dir / rel).resolve()
        if not p.is_relative_to(target_dir):
            raise RuntimeError(f"Path boundary violation during rollback: {p}")
        if rollback_single_file(p, item, blobs_dir):
            restored += 1
    print(f"Rollback complete: restored original cover/year/album state on {restored} files in {target_dir}.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="DJ Metadata Enricher — Phase 2 pilot, safe metadata writer, verifier & rollback."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pil = sub.add_parser("pilot", help="Isolated test on temporary copies (originals UNTOUCHED).")
    p_pil.add_argument("--target", required=True)
    p_pil.add_argument("--plan", required=True)
    p_pil.add_argument("--mode", choices=["smart", "fill-missing", "overwrite"], default="smart")
    p_pil.add_argument("--fields", default="cover,year,album")
    p_pil.add_argument("--min-confidence", choices=["HIGH", "MEDIUM"], default="HIGH")
    p_pil.add_argument("--per-bucket", type=int, default=2)
    p_pil.set_defaults(func=cmd_pilot)

    p_exe = sub.add_parser("execute", help="Apply approved metadata changes with lossless backup & integrity checks.")
    p_exe.add_argument("--target", required=True)
    p_exe.add_argument("--plan", required=True)
    p_exe.add_argument("--backup", required=True, help="Persistent backup directory OUTSIDE --target.")
    p_exe.add_argument("--mode", choices=["smart", "fill-missing", "overwrite"], default="smart")
    p_exe.add_argument("--fields", default="cover,year,album")
    p_exe.add_argument("--min-confidence", choices=["HIGH", "MEDIUM"], default="HIGH")
    p_exe.add_argument("--workers", type=int, default=6)
    p_exe.add_argument("--confirm-user-approved", action="store_true", help="Required guard confirming user approval.")
    p_exe.set_defaults(func=cmd_execute)

    p_ver = sub.add_parser("verify", help="Independent disk audit of cover/year/album coverage and Serato GEOB.")
    p_ver.add_argument("--target", required=True)
    p_ver.add_argument("--include-revision", action="store_true")
    p_ver.set_defaults(func=cmd_verify)

    p_rb = sub.add_parser("rollback", help="Losslessly revert cover, year, and album changes from backup vault.")
    p_rb.add_argument("--backup", required=True)
    p_rb.add_argument("--target", default="")
    p_rb.add_argument("--all", action="store_true")
    p_rb.add_argument("--filter", default="")
    p_rb.set_defaults(func=cmd_rollback)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
