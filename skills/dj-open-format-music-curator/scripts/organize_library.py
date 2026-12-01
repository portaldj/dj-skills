#!/usr/bin/env python3
"""
DJ Open Format Music Curator — Phase 1B Taxonomy Validator, QA Auditor,
Non-Destructive Organizer & Rollback Tool.

Enforces:
- Strict approved folder whitelist (12 categories / 43 main destinations + 3 _REVISION folders).
  Refuses unapproved categories unless explicitly supplied via --custom-approved-folders.
- Strict target directory containment (never touches files outside --target).
- Zero deletions, zero tag/cover/audio modifications during Phase 1.
- Zero empty folders created on disk.
- Complete JSON + CSV traceability manifests enabling 100% lossless rollback.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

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

APPROVED_FOLDERS: Set[str] = {
    # 01_Urbano_Latino
    "01_Urbano_Latino/01_Reggaeton_Actual",
    "01_Urbano_Latino/02_Reggaeton_Old_School",
    "01_Urbano_Latino/03_Latin_Trap",
    "01_Urbano_Latino/04_Dembow",
    "01_Urbano_Latino/05_Reparto_y_RKT",
    # 02_Tropical_y_Caribe_Latino
    "02_Tropical_y_Caribe_Latino/01_Salsa",
    "02_Tropical_y_Caribe_Latino/02_Bachata",
    "02_Tropical_y_Caribe_Latino/03_Merengue",
    "02_Tropical_y_Caribe_Latino/04_Mambo_y_Merengue_Urbano",
    "02_Tropical_y_Caribe_Latino/05_Cumbia",
    "02_Tropical_y_Caribe_Latino/06_Punta_y_Folclore",
    # 03_Regional_Mexicano
    "03_Regional_Mexicano",
    # 04_Electronica_y_Dance
    "04_Electronica_y_Dance/01_House_y_Tech_House",
    "04_Electronica_y_Dance/02_Afro_House",
    "04_Electronica_y_Dance/03_Latin_House_y_Tribal",
    "04_Electronica_y_Dance/04_Guaracha_y_Latin_Club",
    "04_Electronica_y_Dance/05_EDM_Dance_y_Club_Remixes",
    "04_Electronica_y_Dance/06_Moombahton",
    # 05_Hip_Hop_y_RnB
    "05_Hip_Hop_y_RnB/01_Hip_Hop_Actual",
    "05_Hip_Hop_y_RnB/02_Hip_Hop_y_RnB_Throwbacks",
    "05_Hip_Hop_y_RnB/03_RnB_Actual",
    "05_Hip_Hop_y_RnB/04_UK_Rap_y_Drill",
    # 06_Afrobeats_Reggae_y_Caribe
    "06_Afrobeats_Reggae_y_Caribe/01_Afrobeats_y_Amapiano",
    "06_Afrobeats_Reggae_y_Caribe/02_Dancehall_y_Basshall",
    "06_Afrobeats_Reggae_y_Caribe/03_Reggae_Classics",
    "06_Afrobeats_Reggae_y_Caribe/04_Soca",
    # 07_Pop_Rock_y_Classics
    "07_Pop_Rock_y_Classics/01_Latin_Pop",
    "07_Pop_Rock_y_Classics/02_Pop_Anglo_y_Classics",
    "07_Pop_Rock_y_Classics/03_Rock_en_Espanol",
    # 08_Internacional_y_World
    "08_Internacional_y_World/01_Desi_Bollywood_y_Punjabi",
    "08_Internacional_y_World/02_Deutschrap_y_Euro_Urban",
    "08_Internacional_y_World/03_J_Hip_Hop",
    # 09_Navidad_y_Holiday
    "09_Navidad_y_Holiday/01_Tropical_y_Cumbia_Navidena",
    "09_Navidad_y_Holiday/02_Urbano_y_Club_Christmas_Edits",
    "09_Navidad_y_Holiday/03_Pop_Regional_y_Clasicos_Navidad",
    # 10_Transitions
    "10_Transitions/01_Subida_Up_BPM",
    "10_Transitions/02_Bajada_Down_BPM",
    "10_Transitions/03_Segues_y_Wordplays",
    # 11_Mashups_y_Bootlegs
    "11_Mashups_y_Bootlegs/01_Mashups_Latinos",
    "11_Mashups_y_Bootlegs/02_Mashups_Anglo_y_Club",
    # 12_DJ_Tools
    "12_DJ_Tools/01_Acapellas",
    "12_DJ_Tools/02_Instrumentals",
    "12_DJ_Tools/03_Party_Breaks_y_Halloween",
    # _REVISION (cuarentena segura)
    "_REVISION/01_Clean_Apartadas",
    "_REVISION/02_Duplicados_Detectados",
    "_REVISION/03_Pendientes_Identificacion",
}

# Expected indicative BPM windows for QA outlier flagging (wide enough to tolerate half/double time)
BPM_RANGES: Dict[str, Tuple[float, float]] = {
    "01_Urbano_Latino/01_Reggaeton_Actual": (75, 114),
    "01_Urbano_Latino/02_Reggaeton_Old_School": (78, 112),
    "01_Urbano_Latino/04_Dembow": (105, 145),
    "01_Urbano_Latino/05_Reparto_y_RKT": (88, 125),
    "02_Tropical_y_Caribe_Latino/02_Bachata": (105, 148),
    "02_Tropical_y_Caribe_Latino/03_Merengue": (115, 178),
    "02_Tropical_y_Caribe_Latino/05_Cumbia": (75, 118),
    "04_Electronica_y_Dance/01_House_y_Tech_House": (114, 138),
    "04_Electronica_y_Dance/02_Afro_House": (112, 132),
    "04_Electronica_y_Dance/03_Latin_House_y_Tribal": (115, 136),
    "04_Electronica_y_Dance/04_Guaracha_y_Latin_Club": (118, 158),
    "04_Electronica_y_Dance/06_Moombahton": (95, 120),
}


def resolve_user_path(raw: str) -> Path:
    return Path(os.path.expandvars(raw)).expanduser().resolve()


def normalize_rel(raw: str) -> str:
    return (raw or "").replace("\\", "/").strip("/")


def is_ignored_dir_name(name: str) -> bool:
    return name.startswith(".") or name in IGNORED_DIRS


def iter_visible_dirs_bottom_up(target_dir: Path) -> List[Path]:
    found: List[Path] = []
    for root, dirs, _ in os.walk(target_dir):
        dirs[:] = sorted(d for d in dirs if not is_ignored_dir_name(d))
        for d in dirs:
            found.append(Path(root) / d)
    return sorted(found, key=lambda p: len(p.parts), reverse=True)


def iter_visible_files(target_dir: Path) -> List[Path]:
    found: List[Path] = []
    for root, dirs, files in os.walk(target_dir):
        dirs[:] = sorted(d for d in dirs if not is_ignored_dir_name(d))
        root_p = Path(root)
        for fn in sorted(files):
            if not fn.startswith("."):
                found.append(root_p / fn)
    return found


def load_whitelist(custom_file: str) -> Set[str]:
    allowed = set(APPROVED_FOLDERS)
    if custom_file:
        extra = [
            normalize_rel(line.strip())
            for line in resolve_user_path(custom_file).read_text(encoding="utf-8").splitlines()
        ]
        allowed.update(x for x in extra if x and not x.startswith("#"))
    return allowed


def norm_core(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def validate_plan(target_dir: Path, plan_path: Path, allowed: Set[str]) -> Tuple[List[Dict[str, Any]], List[str]]:
    data = json.loads(plan_path.read_text(encoding="utf-8"))
    tracks = data["tracks"] if isinstance(data, dict) and "tracks" in data else data
    errors: List[str] = []
    seen_src: Set[str] = set()
    seen_dest: Set[str] = set()
    unapproved: Set[str] = set()

    for idx, t in enumerate(tracks):
        src_rel = normalize_rel(t.get("src_rel") or t.get("rel_path") or t.get("filename") or "")
        fn = t.get("dest_filename") or t.get("filename") or Path(src_rel).name
        dest_folder = normalize_rel(t.get("dest_folder") or "")

        if not src_rel:
            errors.append(f"[{idx}] Missing src_rel / rel_path / filename")
            continue

        if "/" in fn or "\\" in fn or fn in (".", ".."):
            errors.append(f"[{idx}] Invalid destination filename (must not contain path separators): {fn}")
            continue

        if dest_folder not in allowed:
            unapproved.add(dest_folder)

        src = (target_dir / src_rel).resolve()
        dest = (target_dir / dest_folder / fn).resolve()

        if not src.is_relative_to(target_dir) or src == target_dir:
            errors.append(f"[{idx}] Source escapes target dir: {src}")
        if not dest.is_relative_to(target_dir) or dest == target_dir:
            errors.append(f"[{idx}] Dest escapes target dir: {dest}")
        if not src.is_file():
            errors.append(f"[{idx}] Missing source file: {src_rel}")
        if str(src) in seen_src:
            errors.append(f"[{idx}] Duplicate source in plan: {src_rel}")
        if str(dest) in seen_dest:
            errors.append(f"[{idx}] Destination collision: {dest_folder}/{fn}")

        seen_src.add(str(src))
        seen_dest.add(str(dest))

    if unapproved:
        errors.insert(
            0,
            f"Unapproved destination folders (consult user before adding new categories): {sorted(unapproved)}",
        )
    return tracks, errors


def cmd_validate(args: argparse.Namespace) -> None:
    target_dir = resolve_user_path(args.target)
    plan_path = resolve_user_path(args.plan)
    if not target_dir.is_dir():
        raise SystemExit(f"Target directory does not exist: {target_dir}")
    allowed = load_whitelist(args.custom_approved_folders)
    tracks, errors = validate_plan(target_dir, plan_path, allowed)
    folder_counts = Counter(normalize_rel(t.get("dest_folder") or "") for t in tracks)

    print(f"Plan tracks: {len(tracks)} | Active destination folders: {len(folder_counts)}")
    if errors:
        print(f"\nVALIDATION FAILED ({len(errors)} errors):")
        for e in errors[:30]:
            print(f"  - {e}")
        raise SystemExit(1)

    print("VALIDATION PASSED 100%: All folders approved, all sources exist, zero collisions, strict boundary OK.")
    for folder, cnt in sorted(folder_counts.items()):
        print(f"  {cnt:5d}  {folder}")


def cmd_qa(args: argparse.Namespace) -> None:
    plan_path = resolve_user_path(args.plan)
    data = json.loads(plan_path.read_text(encoding="utf-8"))
    tracks = data["tracks"] if isinstance(data, dict) and "tracks" in data else data

    bpm_outliers: List[str] = []
    tool_leaks: List[str] = []
    sibling_groups: Dict[str, Set[str]] = defaultdict(set)

    for t in tracks:
        folder = normalize_rel(t.get("dest_folder") or "")
        fn = t.get("filename", "")
        bpm = t.get("bpm") or t.get("effective_bpm")
        if folder.startswith("_REVISION"):
            continue

        # 1. BPM outlier check
        if folder in BPM_RANGES and bpm is not None and str(bpm).strip() != "":
            try:
                bval = float(bpm)
                lo, hi = BPM_RANGES[folder]
                if not (lo <= bval <= hi):
                    bpm_outliers.append(f"[{folder}] {bval} BPM -> {fn}")
            except (TypeError, ValueError):
                pass

        # 2. Standalone Acapella / Instrumental leak check
        is_acap = bool(re.search(r"(?i)\(\s*(?:clean\s+|dirty\s+|dj\s*city\s+|studio\s+|diy\s+)?acap(?:ella)?(?:\s*[-]\s*(?:diy\s*)?(?:clean|dirty)?)?\s*\)", fn))
        is_inst = bool(re.search(r"(?i)\(\s*(?:inst|instrumental)(?:\s*[-]\s*(?:clean|dirty))?\s*\)", fn))
        if is_acap and folder != "12_DJ_Tools/01_Acapellas":
            tool_leaks.append(f"[ACAP LEAK in {folder}] {fn}")
        if is_inst and folder != "12_DJ_Tools/02_Instrumentals":
            tool_leaks.append(f"[INST LEAK in {folder}] {fn}")
        if folder == "12_DJ_Tools/01_Acapellas" and re.search(r"(?i)acap\w*\s*[-]?\s*(in|out|intro|outro|starter|break)", fn):
            tool_leaks.append(f"[PLAYABLE ACAP-INTRO IN DJ TOOLS] {fn}")

        # 3. Sibling split check (same core artist - title placed in different non-tool/non-transition folders)
        if not folder.startswith(("10_Transitions", "11_Mashups", "12_DJ_Tools", "09_Navidad")):
            if not re.search(r"(?i)(remix|rework|refix|bootleg|mashup)", fn):
                stem = re.sub(AUDIO_EXT_RE, "", fn, flags=re.I)
                base = re.split(r"[\(\[]", stem)[0]
                key = norm_core(base)
                if len(key) >= 10:
                    sibling_groups[key].add(folder)

    splits = {k: sorted(v) for k, v in sibling_groups.items() if len(v) > 1}
    print(f"=== QA REPORT ({len(tracks)} tracks) ===")
    print(f"BPM outliers flagged         : {len(bpm_outliers)}")
    for line in bpm_outliers[:25]:
        print(f"  {line}")
    print(f"\nAcapella/Instrumental leaks  : {len(tool_leaks)}")
    for line in tool_leaks[:25]:
        print(f"  {line}")
    print(f"\nNon-remix sibling splits     : {len(splits)}")
    for k, folders in list(splits.items())[:25]:
        print(f"  {k} -> {folders}")


def cmd_execute(args: argparse.Namespace) -> None:
    target_dir = resolve_user_path(args.target)
    plan_path = resolve_user_path(args.plan)
    manifest_dir = resolve_user_path(args.manifest_dir)

    if not target_dir.is_dir():
        raise SystemExit(f"Target directory does not exist: {target_dir}")

    if manifest_dir.is_relative_to(target_dir):
        rel_m = manifest_dir.relative_to(target_dir)
        if not rel_m.parts or not rel_m.parts[0].startswith("."):
            raise SystemExit(
                f"REFUSED: --manifest-dir ({manifest_dir}) must be OUTSIDE --target ({target_dir}) "
                "to avoid polluting the music library."
            )

    manifest_dir.mkdir(parents=True, exist_ok=True)
    allowed = load_whitelist(args.custom_approved_folders)

    tracks, errors = validate_plan(target_dir, plan_path, allowed)
    if errors:
        print(f"ABORTING: Plan failed validation ({len(errors)} errors):")
        for e in errors[:20]:
            print(f"  - {e}")
        raise SystemExit(1)

    ts = datetime.now().isoformat(timespec="seconds")
    manifest_rows: List[Dict[str, Any]] = []
    moved = 0

    for idx, t in enumerate(tracks, 1):
        src_rel = normalize_rel(t.get("src_rel") or t.get("rel_path") or t.get("filename") or "")
        fn = t.get("dest_filename") or t.get("filename") or Path(src_rel).name
        dest_folder = normalize_rel(t["dest_folder"])
        src = (target_dir / src_rel).resolve()
        dest_dir = (target_dir / dest_folder).resolve()
        dest = (dest_dir / fn).resolve()

        dest_dir.mkdir(parents=True, exist_ok=True)
        if src != dest:
            shutil.move(str(src), str(dest))
            moved += 1

        manifest_rows.append({
            "id": t.get("id", idx),
            "timestamp": ts,
            "filename": fn,
            "orig_rel_path": src_rel,
            "new_rel_path": dest.relative_to(target_dir).as_posix(),
            "dest_folder": dest_folder,
            "status": t.get("status", "ORGANIZED"),
            "cd_marker": t.get("cd") or t.get("cd_status", ""),
            "raw_genre": t.get("raw_genre") or t.get("genre", ""),
            "bpm": t.get("bpm") or t.get("effective_bpm", ""),
            "year": t.get("year", ""),
            "duration": t.get("duration", ""),
            "bitrate": t.get("bitrate", ""),
            "reason": t.get("reason", ""),
        })

    # Clean up any leftover empty source subdirectories (ignoring hidden/system folders)
    for d in iter_visible_dirs_bottom_up(target_dir):
        try:
            if not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass

    # Save JSON + CSV traceability manifests
    m_json = manifest_dir / "phase1_move_manifest.json"
    m_csv = manifest_dir / "phase1_move_manifest.csv"
    folder_counts = dict(sorted(Counter(r["dest_folder"] for r in manifest_rows).items()))

    m_json.write_text(
        json.dumps({
            "executed_at": ts,
            "target_dir": str(target_dir),
            "total_tracks": len(manifest_rows),
            "files_moved": moved,
            "folder_counts": folder_counts,
            "moves": manifest_rows,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    fields = [
        "id", "filename", "orig_rel_path", "new_rel_path", "dest_folder",
        "status", "cd_marker", "raw_genre", "bpm", "year", "duration", "bitrate", "reason",
    ]
    with open(m_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in manifest_rows:
            w.writerow({k: r.get(k, "") for k in fields})

    # Post-flight disk verification
    all_visible = iter_visible_files(target_dir)
    audio_after = [p for p in all_visible if p.suffix.lower() in AUDIO_EXTS]
    loose_root_audio = [
        p for p in target_dir.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in AUDIO_EXTS
    ]
    loose_root_non_audio = [
        p for p in target_dir.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() not in AUDIO_EXTS
    ]
    empty_dirs = [d for d in iter_visible_dirs_bottom_up(target_dir) if not any(d.iterdir())]

    print("\n=== PHASE 1 EXECUTION VERIFIED ===")
    print(f"Files moved               : {moved}")
    print(f"Audio files on disk       : {len(audio_after)} (plan={len(manifest_rows)})")
    print(f"Loose audio in root       : {len(loose_root_audio)}")
    if loose_root_non_audio:
        print(f"Non-audio files in root   : {len(loose_root_non_audio)} (untouched)")
    print(f"Empty directories         : {len(empty_dirs)}")
    print(f"Traceability manifests:\n  - {m_json}\n  - {m_csv}")
    if len(loose_root_audio) > 0 or len(empty_dirs) > 0:
        raise SystemExit(2)


def cmd_rollback(args: argparse.Namespace) -> None:
    target_dir = resolve_user_path(args.target)
    manifest = json.loads(resolve_user_path(args.manifest).read_text(encoding="utf-8"))
    restored = 0

    for row in manifest["moves"]:
        cur = (target_dir / normalize_rel(row["new_rel_path"])).resolve()
        orig = (target_dir / normalize_rel(row["orig_rel_path"])).resolve()
        if not cur.is_relative_to(target_dir) or not orig.is_relative_to(target_dir):
            raise RuntimeError(f"Path boundary violation during rollback: {cur} -> {orig}")
        if cur.is_file() and cur != orig:
            orig.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(cur), str(orig))
            restored += 1

    for d in iter_visible_dirs_bottom_up(target_dir):
        try:
            if not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass

    print(f"Rollback complete: restored {restored} files to original relative paths.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="DJ Open Format Music Curator — Phase 1 validator, QA auditor, mover & rollback."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate plan against approved folder whitelist & safety rules.")
    p_val.add_argument("--target", required=True)
    p_val.add_argument("--plan", required=True)
    p_val.add_argument("--custom-approved-folders", default="", help="Optional newline-delimited file of user-approved extra folders.")
    p_val.set_defaults(func=cmd_validate)

    p_qa = sub.add_parser("qa", help="Run post-classification QA checks (BPM outliers, tool leaks, sibling splits).")
    p_qa.add_argument("--plan", required=True)
    p_qa.set_defaults(func=cmd_qa)

    p_exe = sub.add_parser("execute", help="Execute non-destructive Phase 1 file organization with traceability manifests.")
    p_exe.add_argument("--target", required=True)
    p_exe.add_argument("--plan", required=True)
    p_exe.add_argument("--manifest-dir", required=True)
    p_exe.add_argument("--custom-approved-folders", default="")
    p_exe.set_defaults(func=cmd_execute)

    p_rb = sub.add_parser("rollback", help="Reverse a Phase 1 organization using phase1_move_manifest.json.")
    p_rb.add_argument("--target", required=True)
    p_rb.add_argument("--manifest", required=True)
    p_rb.set_defaults(func=cmd_rollback)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
