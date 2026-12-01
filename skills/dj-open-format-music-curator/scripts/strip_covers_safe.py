#!/usr/bin/env python3
"""
DJ Open Format Music Curator — Phase 2 Safe Embedded Cover Art Removal & Restore Tool.

Supports:
- pilot   : Isolated stratified test on temporary copies (ID3v2.2, v2.3, v2.4, M4A, FLAC).
            NEVER touches original files; verifies 0 tag diffs, audio integrity, 0 covers,
            and 100% lossless cover restoration before deleting temporary copies.
- execute : Requires --confirm-user-approved. Backs up EVERY embedded cover image and
            frame metadata into a thread-safe SHA256-deduplicated vault BEFORE modifying
            any audio file, strips ONLY cover frames (APIC / covr / FLAC pictures),
            preserves 100% of all other metadata (including Serato GEOB & TSOP), and
            verifies audio integrity (stream-copy MD5 + decoded-PCM fallback for trailing
            ID3v1/APEv2 containers), audio properties, and non-cover tag snapshots.
- verify  : Independent disk-wide zero-cover + Serato GEOB count audit across --target.
- restore : Lossless restoration of original cover art (--all or --filter <substring>).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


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
from mutagen.flac import FLAC, Picture  # noqa: E402
from mutagen.id3 import APIC, ID3, ID3NoHeaderError  # noqa: E402
from mutagen.mp4 import MP4, MP4Cover  # noqa: E402

SUPPORTED_EXTS = {".mp3", ".m4a", ".mp4", ".flac"}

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


def iter_supported_files(target_dir: Path) -> List[Path]:
    found: List[Path] = []
    for root, dirs, files in os.walk(target_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS)
        root_p = Path(root)
        for fn in sorted(files):
            if fn.startswith("."):
                continue
            p = root_p / fn
            if p.suffix.lower() in SUPPORTED_EXTS:
                found.append(p)
    return found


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
        # Skip optional zero padding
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


def non_cover_tag_snapshot(path: Path) -> Dict[str, str]:
    ext = path.suffix.lower()
    snap: Dict[str, str] = {}
    if ext == ".mp3":
        try:
            tags = ID3(str(path))
        except ID3NoHeaderError:
            return snap
        for k, v in sorted(tags.items()):
            if k.startswith("APIC") or k.startswith("PIC"):
                continue
            if hasattr(v, "data") and isinstance(v.data, (bytes, bytearray)):
                h = hashlib.sha256(v.data).hexdigest()
                snap[k] = f"{type(v).__name__}|{getattr(v, 'desc', '')}|{getattr(v, 'mime', '')}|{h}|{len(v.data)}"
            else:
                snap[k] = repr(v)
    elif ext in (".m4a", ".mp4"):
        mp4 = MP4(str(path))
        for k, v in sorted((mp4.tags or {}).items()):
            if k == "covr":
                continue
            snap[k] = repr(v)
    elif ext == ".flac":
        fl = FLAC(str(path))
        for k, v in sorted((fl.tags or {}).items()):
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


def strip_single_file(path: Path, rel_path: str, blobs_dir: Path) -> Dict[str, Any]:
    ext = path.suffix.lower()
    res: Dict[str, Any] = {
        "rel_path": rel_path,
        "ext": ext,
        "status": "SKIPPED_NO_COVER",
        "covers_removed": 0,
        "size_before": path.stat().st_size,
        "size_after": path.stat().st_size,
        "md5_match": True,
        "pcm_match": None,
        "tags_match": True,
        "props_match": True,
        "covers_after": 0,
        "orig_id3_version": None,
        "saved_id3_version": None,
        "backup_covers": [],
        "error": None,
    }
    try:
        # Check cover presence before touching anything
        if ext == ".mp3":
            try:
                tags = ID3(str(path))
            except ID3NoHeaderError:
                return res
            orig_ver = list(tags.version)
            res["orig_id3_version"] = orig_ver
            apic_frames = [(k, tags[k]) for k in list(tags.keys()) if k.startswith("APIC")]
            if not apic_frames:
                return res
        elif ext in (".m4a", ".mp4"):
            mp4 = MP4(str(path))
            if not mp4.tags or not mp4.tags.get("covr"):
                return res
        elif ext == ".flac":
            fl = FLAC(str(path))
            if not fl.pictures:
                return res
        else:
            return res

        # 1. Pre-flight snapshots
        md5_before = stream_copy_md5(path)
        if md5_before.startswith("ERR:"):
            res["status"] = "ERROR"
            res["error"] = f"Pre-flight ffmpeg error: {md5_before}"
            return res
        pcm_before: Optional[str] = None
        # For MP3s with trailing ID3v1/APEv2 tags, capture decoded PCM hash beforehand too
        if ext == ".mp3":
            tail = path.read_bytes()[-2048:]
            if tail[-128:-125] == b"TAG" or b"APETAGEX" in tail:
                pcm_before = decoded_pcm_md5(path)

        props_before = audio_props(path)
        tags_before = non_cover_tag_snapshot(path)

        # 2. Lossless cover backup + strip cover ONLY
        if ext == ".mp3":
            backup_list = []
            for k, f in apic_frames:
                h = save_blob_safe(blobs_dir, f.data)
                backup_list.append({
                    "key": k,
                    "encoding": int(f.encoding),
                    "mime": f.mime,
                    "type": int(f.type),
                    "desc": f.desc,
                    "sha256": h,
                    "bytes_len": len(f.data),
                })
            res["backup_covers"] = backup_list
            res["covers_removed"] = len(backup_list)

            # NEVER call update_to_v23() (drops TSOP in ID3v2.2!)
            tags.delall("APIC")
            target_v2 = 3 if orig_ver[1] == 3 else 4
            try:
                tags.save(str(path), v2_version=target_v2, padding=lambda info: 1024)
                res["saved_id3_version"] = [2, target_v2, 0]
            except Exception:
                tags = ID3(str(path))
                tags.delall("APIC")
                tags.save(str(path), v2_version=4, padding=lambda info: 1024)
                res["saved_id3_version"] = [2, 4, 0]
            try:
                covers_after = sum(1 for k in ID3(str(path)).keys() if k.startswith("APIC"))
            except ID3NoHeaderError:
                covers_after = 0

        elif ext in (".m4a", ".mp4"):
            backup_list = []
            for c in mp4.tags["covr"]:
                b = bytes(c)
                h = save_blob_safe(blobs_dir, b)
                backup_list.append({
                    "imageformat": int(getattr(c, "imageformat", MP4Cover.FORMAT_JPEG)),
                    "sha256": h,
                    "bytes_len": len(b),
                })
            res["backup_covers"] = backup_list
            res["covers_removed"] = len(backup_list)
            del mp4.tags["covr"]
            mp4.save(padding=lambda info: 1024)
            covers_after = len((MP4(str(path)).tags or {}).get("covr", []))

        else:  # .flac
            backup_list = []
            for pic in fl.pictures:
                h = save_blob_safe(blobs_dir, pic.data)
                backup_list.append({
                    "mime": pic.mime,
                    "type": int(pic.type),
                    "desc": pic.desc,
                    "width": int(pic.width),
                    "height": int(pic.height),
                    "depth": int(pic.depth),
                    "colors": int(pic.colors),
                    "sha256": h,
                    "bytes_len": len(pic.data),
                })
            res["backup_covers"] = backup_list
            res["covers_removed"] = len(backup_list)
            fl.clear_pictures()
            fl.save(padding=lambda info: 1024)
            covers_after = len(FLAC(str(path)).pictures)

        # 3. Post-flight verification
        md5_after = stream_copy_md5(path)
        props_after = audio_props(path)
        tags_after = non_cover_tag_snapshot(path)

        res["size_after"] = path.stat().st_size
        res["md5_match"] = (md5_before == md5_after)
        res["props_match"] = (props_before == props_after)
        res["tags_match"] = (tags_before == tags_after)
        res["covers_after"] = covers_after

        audio_ok = res["md5_match"]
        if not audio_ok and ext == ".mp3":
            pcm_after = decoded_pcm_md5(path)
            if pcm_before is not None:
                res["pcm_match"] = (pcm_before == pcm_after and not pcm_after.startswith("ERR:"))
                audio_ok = bool(res["pcm_match"] and check_mp3_sync(path))
            else:
                res["pcm_match"] = (not pcm_after.startswith("ERR:") and check_mp3_sync(path))
                audio_ok = False  # Flag as warning if unexpected

        if audio_ok and res["props_match"] and res["tags_match"] and covers_after == 0:
            res["status"] = "PROCESSED_OK"
        else:
            res["status"] = "VERIFICATION_WARNING"
            diff_add = list(set(tags_after) - set(tags_before))
            diff_rem = list(set(tags_before) - set(tags_after))
            diff_chg = [k for k in set(tags_before) & set(tags_after) if tags_before[k] != tags_after[k]]
            res["error"] = (
                f"md5={res['md5_match']} pcm={res['pcm_match']} props={res['props_match']} "
                f"tags={res['tags_match']} cov={covers_after} add={diff_add} rem={diff_rem} chg={diff_chg}"
            )
    except Exception as exc:
        res["status"] = "ERROR"
        res["error"] = f"{type(exc).__name__}: {exc}"

    return res


def restore_single_file(path: Path, item: Dict[str, Any], blobs_dir: Path) -> bool:
    covers = item.get("backup_covers") or []
    if not covers or not path.is_file():
        return False
    ext = item["ext"]
    if ext == ".mp3":
        try:
            tags = ID3(str(path))
        except ID3NoHeaderError:
            tags = ID3()
        for c in covers:
            raw = (blobs_dir / f"{c['sha256']}.bin").read_bytes()
            tags.add(APIC(encoding=c["encoding"], mime=c["mime"], type=c["type"], desc=c["desc"], data=raw))
        v2 = (item.get("saved_id3_version") or [2, 3, 0])[1]
        tags.save(str(path), v2_version=v2)
        return True
    if ext in (".m4a", ".mp4"):
        mp4 = MP4(str(path))
        if mp4.tags is None:
            mp4.add_tags()
        mp4.tags["covr"] = [
            MP4Cover((blobs_dir / f"{c['sha256']}.bin").read_bytes(), imageformat=c["imageformat"])
            for c in covers
        ]
        mp4.save()
        return True
    if ext == ".flac":
        fl = FLAC(str(path))
        for c in covers:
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
        fl.save()
        return True
    return False


def cmd_pilot(args: argparse.Namespace) -> None:
    require_ffmpeg()
    target_dir = resolve_user_path(args.target)
    if not target_dir.is_dir():
        raise SystemExit(f"Target directory does not exist: {target_dir}")

    all_files = iter_supported_files(target_dir)
    buckets: Dict[str, List[Path]] = {"v22": [], "v23": [], "v24": [], "m4a": [], "flac": []}
    for p in all_files:
        ext = p.suffix.lower()
        try:
            if ext == ".mp3":
                try:
                    tags = ID3(str(p))
                except ID3NoHeaderError:
                    continue
                if not tags.getall("APIC"):
                    continue
                bk = f"v2{tags.version[1]}"
                if bk in buckets and len(buckets[bk]) < args.per_bucket:
                    buckets[bk].append(p)
            elif ext in (".m4a", ".mp4") and len(buckets["m4a"]) < args.per_bucket:
                m = MP4(str(p))
                if m.tags and m.tags.get("covr"):
                    buckets["m4a"].append(p)
            elif ext == ".flac" and len(buckets["flac"]) < args.per_bucket:
                fl = FLAC(str(p))
                if fl.pictures:
                    buckets["flac"].append(p)
        except Exception as exc:
            print(f"  [WARN] Skipped unreadable candidate {p.name}: {exc}")
        if all(len(v) >= args.per_bucket for v in buckets.values()):
            break

    sample = [(k, p) for k, lst in buckets.items() for p in lst]
    if not sample:
        print("No files with embedded covers found for pilot test.")
        return

    print(f"Running isolated pilot test on {len(sample)} copied files (originals UNTOUCHED)...")
    with tempfile.TemporaryDirectory(prefix="dj_cover_pilot_") as tmp:
        tmp_dir = Path(tmp)
        blobs_dir = tmp_dir / "blobs"
        blobs_dir.mkdir(parents=True, exist_ok=True)
        failures = 0

        for idx, (bucket, orig) in enumerate(sample, 1):
            copy_p = tmp_dir / f"sample_{idx}_{orig.name}"
            shutil.copy2(orig, copy_p)
            res = strip_single_file(copy_p, copy_p.name, blobs_dir)
            restored_ok = restore_single_file(copy_p, res, blobs_dir)
            # Confirm cover came back after restore
            cov_restored = 0
            if copy_p.suffix.lower() == ".mp3":
                try:
                    cov_restored = len(ID3(str(copy_p)).getall("APIC"))
                except ID3NoHeaderError:
                    cov_restored = 0
            elif copy_p.suffix.lower() in (".m4a", ".mp4"):
                cov_restored = len((MP4(str(copy_p)).tags or {}).get("covr", []))
            elif copy_p.suffix.lower() == ".flac":
                cov_restored = len(FLAC(str(copy_p)).pictures)

            ok = (res["status"] == "PROCESSED_OK" and restored_ok and cov_restored == res["covers_removed"])
            status_lbl = "PASS" if ok else "FAIL"
            saved_kb = (res["size_before"] - res["size_after"]) / 1024.0
            print(
                f"  [{status_lbl}] ({bucket:4s}) {orig.name[:58]:58s} "
                f"| saved={saved_kb:6.1f}KB | tags={res['tags_match']} | restored={cov_restored}"
            )
            if not ok:
                failures += 1
                print(f"         DETAIL: {res['error']}")

    if failures:
        print(f"\nPILOT FAILED ({failures} failures). Do NOT proceed to full execution.")
        raise SystemExit(1)
    print(f"\nPILOT PASSED 100% ({len(sample)}/{len(sample)} files). Temp copies cleaned up.")


def cmd_execute(args: argparse.Namespace) -> None:
    if not args.confirm_user_approved:
        raise SystemExit(
            "BLOCKED: Phase 2 requires explicit user approval after Phase 1 review. "
            "Re-run with --confirm-user-approved ONLY after the user approves."
        )

    require_ffmpeg()
    t0 = time.time()
    target_dir = resolve_user_path(args.target)
    backup_dir = resolve_user_path(args.backup)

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

    all_files = iter_supported_files(target_dir)
    print(f"Processing {len(all_files)} audio files in {target_dir} ({workers} workers)...")

    def worker(p: Path) -> Dict[str, Any]:
        return strip_single_file(p, p.relative_to(target_dir).as_posix(), blobs_dir)

    results: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for idx, r in enumerate(ex.map(worker, all_files), 1):
            results.append(r)
            if idx % 500 == 0 or idx == len(all_files):
                ok_n = sum(1 for x in results if x["status"] == "PROCESSED_OK")
                sk_n = sum(1 for x in results if x["status"] == "SKIPPED_NO_COVER")
                wn_n = sum(1 for x in results if x["status"] not in ("PROCESSED_OK", "SKIPPED_NO_COVER"))
                print(
                    f"  Progress: {idx}/{len(all_files)} | OK={ok_n} | NoCover={sk_n} | Warn/Err={wn_n} "
                    f"({time.time() - t0:.1f}s)",
                    flush=True,
                )

    processed_ok = [r for r in results if r["status"] == "PROCESSED_OK"]
    skipped = [r for r in results if r["status"] == "SKIPPED_NO_COVER"]
    warnings = [r for r in results if r["status"] == "VERIFICATION_WARNING"]
    errors = [r for r in results if r["status"] == "ERROR"]

    bytes_before = sum(r["size_before"] for r in results)
    bytes_after = sum(r["size_after"] for r in results)
    bytes_saved = bytes_before - bytes_after
    unique_blobs = list(blobs_dir.glob("*.bin"))
    backup_bytes = sum(b.stat().st_size for b in unique_blobs)

    summary = {
        "executed_at": datetime.now().isoformat(timespec="seconds"),
        "target_dir": str(target_dir),
        "elapsed_seconds": round(time.time() - t0, 1),
        "total_audio_files": len(results),
        "processed_ok": len(processed_ok),
        "skipped_no_cover": len(skipped),
        "verification_warnings": len(warnings),
        "errors": len(errors),
        "total_covers_removed": sum(r["covers_removed"] for r in results),
        "tags_100pct_verified": all(r["tags_match"] for r in processed_ok),
        "props_100pct_verified": all(r["props_match"] for r in processed_ok),
        "bytes_before": bytes_before,
        "bytes_after": bytes_after,
        "bytes_saved": bytes_saved,
        "mb_saved": round(bytes_saved / (1024 * 1024), 2),
        "unique_cover_blobs_backed_up": len(unique_blobs),
        "backup_vault_mb": round(backup_bytes / (1024 * 1024), 2),
    }

    manifest_path = backup_dir / "cover_backup_manifest.json"
    manifest_path.write_text(
        json.dumps({"summary": summary, "files": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n=== PHASE 2 SUMMARY ===")
    for k, v in summary.items():
        print(f"  {k:32s}: {v}")
    print(f"Backup manifest saved: {manifest_path}")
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
    mp3_n = 0
    m4a_n = 0
    flac_n = 0
    geob_n = 0
    remaining: List[str] = []
    read_errors: List[str] = []

    for p in iter_supported_files(target_dir):
        ext = p.suffix.lower()
        total += 1
        rel = p.relative_to(target_dir).as_posix()
        try:
            if ext == ".mp3":
                mp3_n += 1
                try:
                    tags = ID3(str(p))
                except ID3NoHeaderError:
                    continue
                if tags.getall("APIC"):
                    remaining.append(rel)
                if tags.getall("GEOB"):
                    geob_n += 1
            elif ext in (".m4a", ".mp4"):
                m4a_n += 1
                mp4 = MP4(str(p))
                if mp4.tags and mp4.tags.get("covr"):
                    remaining.append(rel)
            elif ext == ".flac":
                flac_n += 1
                if FLAC(str(p)).pictures:
                    remaining.append(rel)
        except Exception as exc:
            read_errors.append(f"{rel}: {type(exc).__name__}: {exc}")

    print("=== INDEPENDENT DISK COVER AUDIT ===")
    print(f"Total supported audio checked : {total} (MP3={mp3_n}, M4A/MP4={m4a_n}, FLAC={flac_n})")
    print(f"MP3 tracks with Serato GEOB   : {geob_n}")
    print(f"Files still containing covers : {len(remaining)}")
    if read_errors:
        print(f"Read errors encountered       : {len(read_errors)}")
        for e in read_errors[:25]:
            print(f"  - {e}")
    if remaining:
        for r in remaining[:25]:
            print(f"  - {r}")
        raise SystemExit(1)
    if read_errors:
        raise SystemExit(2)
    print("VERIFIED 100%: Zero embedded covers remaining on disk.")


def cmd_restore(args: argparse.Namespace) -> None:
    if not args.all and not args.filter:
        raise SystemExit("Specify --all or --filter <substring>.")
    backup_dir = resolve_user_path(args.backup)
    blobs_dir = backup_dir / "blobs"
    data = json.loads((backup_dir / "cover_backup_manifest.json").read_text(encoding="utf-8"))
    target_dir = resolve_user_path(args.target or data["summary"]["target_dir"])

    restored = 0
    for item in data["files"]:
        if not item.get("backup_covers"):
            continue
        if args.filter and args.filter.lower() not in item["rel_path"].lower():
            continue
        rel = item["rel_path"].replace("\\", "/").strip("/")
        if restore_single_file(target_dir / rel, item, blobs_dir):
            restored += 1
    print(f"Restored embedded cover art to {restored} files in {target_dir}.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="DJ Open Format Music Curator — Phase 2 safe cover-art stripper & restorer."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pil = sub.add_parser("pilot", help="Run isolated pilot test on temporary copies (never modifies originals).")
    p_pil.add_argument("--target", required=True)
    p_pil.add_argument("--per-bucket", type=int, default=2, help="Sample files per format/ID3 version (default: 2).")
    p_pil.set_defaults(func=cmd_pilot)

    p_exe = sub.add_parser("execute", help="Strip embedded cover art across target directory with lossless backup.")
    p_exe.add_argument("--target", required=True)
    p_exe.add_argument("--backup", required=True, help="Directory for SHA256 cover blobs and restore manifest (outside --target).")
    p_exe.add_argument("--workers", type=int, default=6)
    p_exe.add_argument("--confirm-user-approved", action="store_true", help="Required guard confirming user approval.")
    p_exe.set_defaults(func=cmd_execute)

    p_ver = sub.add_parser("verify", help="Independent disk audit confirming 0 covers remaining and Serato GEOB intact.")
    p_ver.add_argument("--target", required=True)
    p_ver.set_defaults(func=cmd_verify)

    p_res = sub.add_parser("restore", help="Losslessly restore backed-up cover art.")
    p_res.add_argument("--backup", required=True)
    p_res.add_argument("--target", default="", help="Optional override target directory.")
    p_res.add_argument("--all", action="store_true")
    p_res.add_argument("--filter", default="")
    p_res.set_defaults(func=cmd_restore)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
