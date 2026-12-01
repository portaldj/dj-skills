#!/usr/bin/env python3
"""
DJ Metadata Enricher — Phase 1 Read-Only Metadata Resolver & Cover Stager.

Strictly READ-ONLY on --target: never modifies, moves, or deletes any audio file.

Features:
- Scans supported DJ audio formats (.mp3, .m4a, .mp4, .flac, .aif, .aiff), safely
  skipping hidden/system dirs, _REVISION/ (by default), WAVs (reported clearly), and
  non-catalog DJ tools (Transitions, Mashups, Party Breaks).
- Intelligent Artist/Title & clause parser that strips DJ pool edits (Intro, Dirty,
  Short Edit, Quick Hit, ReDrum, Camelot/BPM suffixes, etc.) while PRESERVING real
  song subtitles like "(Blue)" or "(It Goes Like)".
- Two-stage Official Remix vs. DJ Bootleg resolver:
  Stage 1 probes whether a remix/version is an OFFICIAL commercial release (Single,
  EP, or Remix Album with its own cover/year).
  Stage 2 falls back cleanly to the clean base track when the remix is an unofficial
  DJ pool edit/bootleg or has no verified commercial release.
- Last.fm API as primary source (using configured API key), complemented by free
  MusicBrainz / Cover Art Archive / iTunes Search verification when Last.fm omits
  release year, returns placeholder artwork, or maps to a compilation album
  (disableable via --lastfm-only).
- Persistent SQLite query cache + polite rate limiting + CDJ-safe JPEG baseline cover
  normalization (default max 600x600 via ffmpeg).
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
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
from mutagen.flac import FLAC  # noqa: E402
from mutagen.id3 import ID3  # noqa: E402
from mutagen.mp4 import MP4  # noqa: E402

SUPPORTED_EXTS = {".mp3", ".m4a", ".mp4", ".flac", ".aif", ".aiff"}
UNSUPPORTED_AUDIO_EXTS = {".wav", ".ogg", ".opus", ".aac", ".wma"}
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

LASTFM_API_URL = "https://ws.audioscrobbler.com/2.0/"
MB_API_URL = "https://musicbrainz.org/ws/2"
CAA_API_URL = "https://coverartarchive.org"
ITUNES_API_URL = "https://itunes.apple.com/search"
USER_AGENT = "PortalDJ-MetadataEnricher/1.0 (+https://github.com/portaldj/dj-skills)"

LASTFM_PLACEHOLDER_HASHES = {
    "2a96cbd8b46e442fc41c2b86b821562f",
    "c6f59c1e5e7240a4c0d427abd71f3dbb",
    "4128a6eb29f94943c9d206c08e625904",
}

CYRILLIC_MAP = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x",
    "А": "A", "Е": "E", "О": "O", "Р": "P", "С": "C", "У": "Y", "Х": "X",
    "И": "e", "и": "e", "Ш": "o", "ш": "o", "Ъ": "u", "ъ": "u",
    "Д": "a", "д": "a",
})

# DJ Pool / structural edit tokens that are ALWAYS stripped from search queries
POOL_NOISE_PATTERNS = [
    r"^(?:super\s+)?(?:clean|dirty|explicit|main|radio(?:\s+edit|\s+version|\s+mix)?|original(?:\s+mix|\s+version)?|album\s+version)$",
    r"^(?:intro|outro|short\s*edit|short|quick\s*hit(?:ter)?|qh|extended(?:\s+mix|\s+edit|\s+version)?|club(?:\s+mix|\s+edit|\s+version)?|dj\s+edit|dj\s+intro|dj\s+outro)$",
    r"^(?:slam(?:\s+intro|\s+edit)?|hype(?:\s+intro|\s+edit|\s+out)?|no\s+hype|redrum|re-?drum|break(?:down)?|beat\s+intro|perc\s+intro|drum\s+intro|hook\s+first|chorus\s+first|steady\s+tempo|direct|cut)$",
    r"^(?:acap(?:ella)?(?:\s*[-]?\s*(?:in|out|intro|outro|starter|break|breakdown|diy|studio|clean|dirty|edit|hook|drop))?|diy\s+acap(?:ella)?|studio\s+acap(?:ella)?|percapella)$",
    r"^(?:inst(?:rumental)?(?:\s*[-]?\s*(?:clean|dirty))?)$",
    r"^(?:(?:europa\s*,\s*)?latino|clean\s*[-/]\s*dirty|dirty\s*[-/]\s*clean|\d{1,2}[ab]\s+\d{2,3}|\d{2,3}\s*bpm|\d+)$",
]

POOL_BRAND_RE = re.compile(
    r"(?i)\b(dj\s*city|djcity|bpm\s*supreme|bpmlatino|bpm\s*latino|direct\s*music\s*service|\bdms\b|"
    r"club\s*killers|clubkillers|heavy\s*hits|crate\s*connect|zipdj|franchise\s*record\s*pool|"
    r"promo\s*only|remix\s*city|mp3poolonline|mastermix|ultimix|funkymix|select\s*mix|x-?mix|"
    r"olix\s*dj|olixdj|dj\s*danny|alex\s*vip|dj\s*maicol|cristhian\s*ariel|lexedit|jpthedj|"
    r"muzik\s*junkies|goodfellas|tall\s*boys|kidcutup|eddie\s*boy|markcutz|beat\s*junkies)\b"
)

UNOFFICIAL_REMIX_RE = re.compile(
    r"(?i)\b(bootleg|rework|re-work|refix|re-fix|flip|private\s+edit|secret\s+weapon|hype\s+edit|"
    r"club\s+edit|dj\s+edit|mashup|mash-up|smashup|multiblend|blend|redrum|re-drum|tone\s*play|"
    r"wordplay|segue|segway|transition|transtion|open\s+show|party\s+break)\b"
)

OFFICIAL_REMIX_RE = re.compile(
    r"(?i)\b(remix|rmx|mix|version|acoustic|unplugged|live|vip|dub|spanglish|english|spanish|pt\.\s*\d+)\b"
)

DJ_EDIT_COMBO_TOKEN_RE = re.compile(
    r"(?i)\b(intro|outro|clean|dirty|explicit|super|short|quick|hit|hitter|qh|extended|club|radio|"
    r"edit|mix|original|main|slam|hype|redrum|break|breakdown|acap|acapella|acappella|inst|instrumental|"
    r"starter|hook|first|steady|tempo|direct|diy|studio|in|out|cut|no|beat|perc|drum|version|latino|europa)\b"
)

COMPILATION_RE = re.compile(
    r"(?i)\b(greatest\s+hits|best\s+of|now\s+that'?s\s+what\s+i\s+call|top\s+\d+|hits\s+20\d{2}|"
    r"hits\s+19\d{2}|compilation|various\s+artists|mega\s*mix|bravo\s+hits|ministry\s+of\s+sound|"
    r"promo\s+only|clubbers?\s+guide|workout|party\s+mix|summer\s+hits|winter\s+hits|latin\s+hits|"
    r"reggaeton\s+hits|reggaeton\s+classics|throwback\s+hits|essential\s+collection|anthology|"
    r"ultimate\s+collection|definitive\s+collection|100\s+hits|50\s+hits|the\s+very\s+best|"
    r"dj\s+pool|record\s+pool|chart\s+hits|billboard\s+hot|hot\s+100|club\s+anthems|dance\s+hits)\b"
)

POOL_JUNK_ALBUM_RE = re.compile(
    r"(?i)(bpm\s*supreme|bpmlatino|dj\s*city|djcity|club\s*killers|direct\s*music\s*service|\bdms\b|"
    r"heavy\s*hits|zipdj|promo\s*only|record\s*pool|dj\s*pool|www\.|\.com|\.net|\.org|http|"
    r"^unknown(?:\s+album)?$|^none$|^n/a$|^single$|^promo$|^download|^pack\b|^vol\.?\s*\d+$)"
)

POOL_JUNK_ARTIST_RE = re.compile(
    r"(?i)(^unknown(?:\s+artist)?$|^various(?:\s+artists)?$|^va$|^track\s*\d+$|^audio\s*\d+$|"
    r"bpm\s*supreme|dj\s*city|djcity|bpmlatino|www\.|\.com|promo\s*only)"
)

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


def build_ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def resolve_api_key(explicit_key: str = "") -> Tuple[str, str]:
    if explicit_key and explicit_key.strip():
        return explicit_key.strip(), "cli"
    env_k = os.environ.get("LASTFM_API_KEY", "").strip()
    if env_k:
        return env_k, "env"
    override = os.environ.get("DJ_SKILLS_CONFIG_DIR", "").strip()
    cfg_p = (Path(override).expanduser().resolve() if override else (Path.home() / ".dj-skills")) / "config.json"
    if cfg_p.is_file():
        try:
            data = json.loads(cfg_p.read_text(encoding="utf-8"))
            fk = str(data.get("lastfm_api_key") or "").strip()
            if fk:
                return fk, "config_file"
        except Exception:
            pass
    return "", "missing"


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
        s = re.sub(r"\b(ft|feat|featuring|vs|x|y|and|con|with)\b", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def text_similarity(a: str, b: str) -> float:
    na, nb = norm_text(a), norm_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def parse_year(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    m = re.search(r"\b(19[4-9]\d|20[0-3]\d)\b", str(raw))
    if not m:
        return None
    y = int(m.group(1))
    cur = datetime.now().year + 1
    if 1940 <= y <= cur:
        return y
    return None


def is_compilation_album(album: str) -> bool:
    if not album:
        return False
    return bool(COMPILATION_RE.search(album))


def is_pool_junk_album(album: str) -> bool:
    a = (album or "").strip()
    if not a:
        return False
    return bool(POOL_JUNK_ALBUM_RE.search(a))


def is_placeholder_image_url(url: str) -> bool:
    u = (url or "").strip()
    if not u or not u.startswith(("http://", "https://")):
        return True
    low = u.lower()
    return any(h in low for h in LASTFM_PLACEHOLDER_HASHES)


def split_artists(artist_raw: str) -> Tuple[str, Optional[str], List[str]]:
    """Extract (primary_artist, secondary_artist, all_artists) from a collab artist string."""
    s = re.sub(r"\s+", " ", (artist_raw or "").strip())
    if not s:
        return "", None, []
    # Split on feat./ft./&/,/x/vs
    parts = re.split(r"(?i)\s*(?:\b(?:feat\.?|ft\.?|featuring|vs\.?|con|with)\b|&|,|\s+x\s+|\s+y\s+)\s*", s)
    cleaned = [p.strip(" -–—()[]") for p in parts if p and p.strip(" -–—()[]")]
    if not cleaned:
        return s, None, [s]
    primary = cleaned[0]
    secondary = cleaned[1] if len(cleaned) > 1 else None
    return primary, secondary, cleaned


def classify_clause(clause_text: str) -> Tuple[str, str]:
    """
    Classify a parenthetical/bracket/dash clause into one of:
      - 'FEAT'             (feat. Artist B)
      - 'POOL_NOISE'       (Intro, Clean, Dirty, Short Edit, DJ City, Extended, Acapella, etc.)
      - 'UNOFFICIAL_REMIX' (Bootleg, ReWork, Olix DJ Remix, DJ Danny Edit, etc.)
      - 'OFFICIAL_REMIX'   (Tiesto Remix, Cedric Gervais Remix, Remix, Acoustic, Salsa Version, etc.)
      - 'TITLE_SUBTITLE'   (Blue, It Goes Like, I Can't Get No, Forget About Me, Vol. 52, etc.)
    """
    raw = re.sub(r"\s+", " ", clause_text.strip(" -–—()[]")).strip()
    if not raw:
        return "POOL_NOISE", ""

    # 1. Featured artist clause
    m_feat = re.match(r"(?i)^(?:feat\.?|ft\.?|featuring|con|with)\s+(.+)$", raw)
    if m_feat:
        return "FEAT", m_feat.group(1).strip()

    # 2. Pure pool noise patterns
    for pat in POOL_NOISE_PATTERNS:
        if re.match(pat, raw, flags=re.I):
            return "POOL_NOISE", raw

    # 3. Known pool brands or unofficial bootleg/rework makers
    if POOL_BRAND_RE.search(raw) or UNOFFICIAL_REMIX_RE.search(raw):
        # If it mentions remix/rework/bootleg/flip/edit by a pool maker -> UNOFFICIAL_REMIX
        if re.search(r"(?i)\b(remix|rmx|bootleg|rework|re-work|refix|re-fix|flip|mashup|edit|mix|version)\b", raw):
            # Pure "DJ City Intro - Dirty" (no remix/bootleg) is POOL_NOISE
            if not re.search(r"(?i)\b(remix|rmx|bootleg|rework|re-work|refix|re-fix|flip|mashup)\b", raw):
                return "POOL_NOISE", raw
            return "UNOFFICIAL_REMIX", raw
        return "POOL_NOISE", raw

    # 4. Composite DJ edit tag made strictly of DJ edit words (e.g. "Intro - Dirty", "Short Edit - Clean", "Acapella In - Dirty")
    stripped_delims = re.sub(r"[-/&,+\s]+", " ", raw).strip()
    remainder = DJ_EDIT_COMBO_TOKEN_RE.sub("", stripped_delims)
    remainder = re.sub(r"[\d\s]+", "", remainder).strip()
    if not remainder:
        return "POOL_NOISE", raw

    # 5. Potential official remix / version (e.g. "Tiesto Remix", "Cedric Gervais Remix", "Remix", "Acoustic", "Salsa Version")
    if OFFICIAL_REMIX_RE.search(raw):
        # Clean embedded DJ noise words inside the remix clause like "Tiesto Remix - Intro Dirty"
        sub_clean = re.sub(
            r"(?i)(?:\s*[-/]\s*|\s+)(?:intro|outro|super\s+clean|clean|dirty|explicit|short\s*edit|quick\s*hit(?:ter)?|qh|extended|club\s*edit|radio\s*edit)\b.*$",
            "",
            raw,
        ).strip(" -/")
        if not sub_clean:
            return "POOL_NOISE", raw
        # Check again if sub_clean is just "Original Mix" / "Extended Mix" / "Club Mix" / "Radio Edit"
        for pat in POOL_NOISE_PATTERNS:
            if re.match(pat, sub_clean, flags=re.I):
                return "POOL_NOISE", sub_clean
        return "OFFICIAL_REMIX", sub_clean

    # 6. Otherwise preserve as genuine part of the song title (e.g. "(Blue)", "(It Goes Like)")
    return "TITLE_SUBTITLE", raw


def detect_non_catalog_reason(rel_path: str, filename: str) -> Optional[str]:
    """Detect DJ Transitions, Mashups, Party Breaks, Open Shows that have no single commercial release."""
    parts = Path(rel_path).parts
    if parts:
        top = parts[0]
        if top == "10_Transitions":
            return "Carpeta 10_Transitions (transición DJ sin álbum comercial único)"
        if top == "11_Mashups_y_Bootlegs":
            return "Carpeta 11_Mashups_y_Bootlegs (mashup multi-canción sin álbum único)"
        if top == "12_DJ_Tools" and len(parts) > 1 and "03_Party_Breaks" in parts[1]:
            return "Carpeta 12_DJ_Tools/03_Party_Breaks_y_Halloween (herramienta DJ sin álbum comercial)"

    n = norm_text(filename)
    if re.search(r"\b(mashup|mash\s*up|marsshup|smashup|multiblend|party\s+break|open\s+show|halloween\s+(?:intro|open|show)|scratch\s+tool|megamix|mega\s+mix|mixtape)\b", n):
        return "Herramienta DJ / Mashup / Party Break detectada en nombre de archivo"

    has_trans_kw = bool(re.search(r"\b(trans|transition|transtion|segue|segway|wordplay|tone\s*play)\b", n))
    if has_trans_kw:
        return "Transición / Segue / Wordplay DJ detectada en nombre de archivo"

    for m in re.finditer(r"\b(\d{2,3})\s*(?:to|-)\s*(\d{2,3})\b", filename, flags=re.I):
        a, b = int(m.group(1)), int(m.group(2))
        ctx = filename[max(0, m.start() - 12):m.start()].lower()
        if "vol" in ctx or "part" in ctx:
            continue
        if 60 <= a <= 185 and 60 <= b <= 185 and abs(a - b) >= 4:
            if re.search(r"(?i)(bpm|trans|edit|bootleg|mix|open\s*caserio|breakdown|segue)", filename):
                return f"Transición de BPM ({a}->{b}) sin lanzamiento comercial único"

    return None


def parse_track_identity(filename: str, tag_artist: str, tag_title: str) -> Dict[str, Any]:
    """
    Extract clean artist, base title, featured artists, official-remix candidate,
    and unofficial-bootleg indicator by cross-referencing tags + filename.
    """
    stem = re.sub(AUDIO_EXT_RE, "", filename, flags=re.I)
    stem = re.sub(r"\s*\(\d+\)\s*$", "", stem)
    stem = re.sub(r"\s+\d{1,2}[AB]\s+\d{2,3}(?:\.\d+)?\s*$", "", stem, flags=re.I)
    stem = re.sub(r"\s+\d{2,3}\s*bpm\s*$", "", stem, flags=re.I)
    stem = re.sub(r"\s+[–—]\s+", " - ", stem).strip()

    fn_artist, fn_title = "", stem
    if " - " in stem:
        fn_artist, fn_title = stem.split(" - ", 1)
        fn_artist, fn_title = fn_artist.strip(), fn_title.strip()

    use_artist = tag_artist.strip()
    if not use_artist or POOL_JUNK_ARTIST_RE.search(use_artist):
        use_artist = fn_artist

    use_title = tag_title.strip()
    if not use_title or re.match(r"(?i)^track\s*\d+$", use_title):
        use_title = fn_title
    elif use_artist and use_title.lower().startswith(use_artist.lower() + " - "):
        use_title = use_title[len(use_artist) + 3:].strip()

    # Collect extra parenthetical/dash clauses from filename if missing in tag title
    # (DJ pools often put the remix credit only in the filename or only in TIT2)
    combined_title_sources = [use_title]
    if fn_title and norm_text(fn_title) != norm_text(use_title):
        combined_title_sources.append(fn_title)

    # Parse clauses on primary chosen title first
    def parse_title_string(raw_t: str) -> Dict[str, Any]:
        t = re.sub(r"\s+[–—]\s+", " - ", raw_t).strip()
        feats: List[str] = []
        official_remixes: List[str] = []
        unofficial_remixes: List[str] = []
        pool_noise: List[str] = []

        # 1. FIRST parse parenthetical/bracket clauses while intact (e.g. "(Intro - Dirty)", "(BPM Supreme Short Edit - Clean)")
        def repl_bracket(m: re.Match) -> str:
            inner = m.group(1) or m.group(2) or ""
            ctype, cval = classify_clause(inner)
            if ctype == "FEAT":
                feats.append(cval)
                return ""
            if ctype == "POOL_NOISE":
                pool_noise.append(cval)
                return ""
            if ctype == "UNOFFICIAL_REMIX":
                unofficial_remixes.append(cval)
                return ""
            if ctype == "OFFICIAL_REMIX":
                official_remixes.append(cval)
                return ""
            # TITLE_SUBTITLE -> keep original brackets!
            return m.group(0)

        cleaned = re.sub(r"\(([^()]*)\)|\[([^\[\]]*)\]", repl_bracket, t)
        cleaned = re.sub(r"\(\s*\)|\[\s*\]", "", cleaned).strip()

        # 2. SECOND split remaining outer " - " dash clauses (now guaranteed outside parentheses!)
        if " - " in cleaned:
            segs = [x.strip() for x in cleaned.split(" - ") if x.strip()]
            head = segs[0]
            for seg in segs[1:]:
                ctype, cval = classify_clause(seg)
                if ctype == "FEAT":
                    feats.append(cval)
                elif ctype == "POOL_NOISE":
                    pool_noise.append(cval)
                elif ctype == "UNOFFICIAL_REMIX":
                    unofficial_remixes.append(cval)
                elif ctype == "OFFICIAL_REMIX":
                    official_remixes.append(cval)
                else:
                    head = f"{head} - {seg}"
            cleaned = head

        # 3. Strip inline trailing "feat. X" not in parentheses
        m_inline_feat = re.search(r"(?i)\s+\b(?:feat\.?|ft\.?|featuring)\s+(.+)$", cleaned)
        if m_inline_feat:
            feats.append(m_inline_feat.group(1).strip())
            cleaned = cleaned[:m_inline_feat.start()]

        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—")
        return {
            "base_title": cleaned,
            "feats": feats,
            "official_remixes": official_remixes,
            "unofficial_remixes": unofficial_remixes,
            "pool_noise": pool_noise,
        }

    p_main = parse_title_string(use_title)
    if len(combined_title_sources) > 1:
        p_alt = parse_title_string(combined_title_sources[1])
        if not p_main["official_remixes"] and p_alt["official_remixes"]:
            p_main["official_remixes"] = p_alt["official_remixes"]
        if not p_main["unofficial_remixes"] and p_alt["unofficial_remixes"]:
            p_main["unofficial_remixes"] = p_alt["unofficial_remixes"]
        if not p_main["feats"] and p_alt["feats"]:
            p_main["feats"] = p_alt["feats"]
        if not p_main["base_title"] and p_alt["base_title"]:
            p_main["base_title"] = p_alt["base_title"]

    primary_artist, secondary_artist, all_artists = split_artists(use_artist)
    # Append featured artists extracted from title if not already listed
    for f in p_main["feats"]:
        _, _, f_list = split_artists(f)
        for fa in f_list:
            if norm_text(fa) not in {norm_text(x) for x in all_artists}:
                all_artists.append(fa)
    if secondary_artist is None and len(all_artists) > 1:
        secondary_artist = all_artists[1]

    official_remix_clause = p_main["official_remixes"][0] if p_main["official_remixes"] else ""
    unofficial_remix_clause = p_main["unofficial_remixes"][0] if p_main["unofficial_remixes"] else ""

    return {
        "raw_artist": use_artist,
        "primary_artist": primary_artist,
        "secondary_artist": secondary_artist,
        "all_artists": all_artists,
        "base_title": p_main["base_title"],
        "featured_artists": p_main["feats"],
        "official_remix_clause": official_remix_clause,
        "unofficial_remix_clause": unofficial_remix_clause,
        "pool_noise_stripped": p_main["pool_noise"],
    }


def read_track_metadata(filepath: Path, target_dir: Path) -> Dict[str, Any]:
    ext = filepath.suffix.lower()
    rec: Dict[str, Any] = {
        "filename": filepath.name,
        "rel_path": filepath.relative_to(target_dir).as_posix(),
        "ext": ext,
        "duration": None,
        "artist": "",
        "title": "",
        "album": "",
        "year": "",
        "genre": "",
        "has_cover": False,
        "has_serato_geob": False,
        "id3_version": None,
        "read_error": None,
    }
    try:
        audio = mutagen.File(str(filepath))
        if audio is None:
            rec["read_error"] = "mutagen returned None"
            return rec
        if getattr(audio, "info", None):
            rec["duration"] = round(getattr(audio.info, "length", 0) or 0, 2)

        tags = audio.tags
        if tags is not None:
            if isinstance(tags, ID3) or ext in (".mp3", ".aif", ".aiff"):
                rec["id3_version"] = list(tags.version) if hasattr(tags, "version") else None

                def g(fid: str) -> str:
                    f = tags.get(fid)
                    return "" if f is None else safe_str(getattr(f, "text", f))

                rec["artist"] = g("TPE1")
                rec["title"] = g("TIT2")
                rec["album"] = g("TALB")
                rec["year"] = g("TDRC") or g("TYER") or g("TORY")
                rec["genre"] = g("TCON")
                rec["has_cover"] = any(k.startswith("APIC") for k in tags.keys())
                rec["has_serato_geob"] = any(k.startswith("GEOB") and "serato" in k.lower() for k in tags.keys())
            elif isinstance(audio, MP4) or ext in (".m4a", ".mp4"):
                rec["artist"] = safe_str(tags.get("\xa9ART"))
                rec["title"] = safe_str(tags.get("\xa9nam"))
                rec["album"] = safe_str(tags.get("\xa9alb"))
                rec["year"] = safe_str(tags.get("\xa9day"))
                rec["genre"] = safe_str(tags.get("\xa9gen"))
                rec["has_cover"] = bool(tags.get("covr"))
                rec["has_serato_geob"] = any("serato" in k.lower() for k in tags.keys())
            elif isinstance(audio, FLAC) or ext == ".flac":
                rec["artist"] = safe_str(tags.get("artist"))
                rec["title"] = safe_str(tags.get("title"))
                rec["album"] = safe_str(tags.get("album"))
                rec["year"] = safe_str(tags.get("date") or tags.get("year"))
                rec["genre"] = safe_str(tags.get("genre"))
                rec["has_cover"] = bool(isinstance(audio, FLAC) and audio.pictures)
    except Exception as exc:
        rec["read_error"] = f"{type(exc).__name__}: {exc}"
    return rec


class SQLiteCache:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS api_cache ("
            "  cache_key TEXT PRIMARY KEY,"
            "  payload TEXT NOT NULL,"
            "  created_at REAL NOT NULL"
            ")"
        )
        self.conn.commit()

    def get(self, key: str, max_age_s: float = 30 * 86400) -> Optional[Any]:
        row = self.conn.execute(
            "SELECT payload, created_at FROM api_cache WHERE cache_key = ?", (key,)
        ).fetchone()
        if not row:
            return None
        payload, created_at = row
        if (time.time() - created_at) > max_age_s:
            return None
        try:
            return json.loads(payload)
        except Exception:
            return None

    def set(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO api_cache (cache_key, payload, created_at) VALUES (?, ?, ?)",
            (key, json.dumps(value, ensure_ascii=False), time.time()),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()


class RateLimiter:
    def __init__(self, min_interval_s: float) -> None:
        self.min_interval = min_interval_s
        self.last_call = 0.0

    def wait(self) -> None:
        now = time.monotonic()
        elapsed = now - self.last_call
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self.last_call = time.monotonic()


class MetadataClient:
    def __init__(self, api_key: str, cache: SQLiteCache, lastfm_only: bool = False) -> None:
        self.api_key = api_key
        self.cache = cache
        self.lastfm_only = lastfm_only
        self.ssl_ctx = build_ssl_context()
        self.rl_lastfm = RateLimiter(0.26)
        self.rl_mb = RateLimiter(1.10)
        self.rl_itunes = RateLimiter(1.50)

    def _http_get_json(self, url: str, limiter: RateLimiter, retries: int = 3) -> Optional[Dict[str, Any]]:
        backoff = 1.5
        for attempt in range(retries):
            limiter.wait()
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=15, context=self.ssl_ctx) as resp:
                    return json.loads(resp.read().decode("utf-8", errors="replace"))
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 503, 502, 500) and attempt < retries - 1:
                    time.sleep(backoff)
                    backoff *= 2
                    continue
                if exc.code == 404:
                    return None
                try:
                    return json.loads(exc.read().decode("utf-8", errors="replace"))
                except Exception:
                    return None
            except Exception:
                if attempt < retries - 1:
                    time.sleep(backoff)
                    backoff *= 2
                    continue
                return None
        return None

    def verify_lastfm_key(self) -> Tuple[bool, str]:
        params = urllib.parse.urlencode({
            "method": "chart.gettoptracks",
            "limit": "1",
            "api_key": self.api_key,
            "format": "json",
        })
        data = self._http_get_json(f"{LASTFM_API_URL}?{params}", self.rl_lastfm, retries=2)
        if not isinstance(data, dict):
            return False, "No se pudo conectar con Last.fm (verifica conexión a internet o DNS)."
        if "error" in data:
            return False, f"Last.fm error {data.get('error')}: {data.get('message', '')}"
        return True, "OK"

    def lastfm_call(self, method: str, extra_params: Dict[str, str]) -> Optional[Dict[str, Any]]:
        norm_params = {k: v for k, v in sorted(extra_params.items()) if v}
        ck = f"lfm:{method}:{json.dumps(norm_params, sort_keys=True, ensure_ascii=False)}"
        cached = self.cache.get(ck)
        if cached is not None:
            return cached

        params = dict(norm_params)
        params["method"] = method
        params["api_key"] = self.api_key
        params["format"] = "json"
        url = f"{LASTFM_API_URL}?{urllib.parse.urlencode(params)}"

        backoff = 2.0
        for attempt in range(3):
            data = self._http_get_json(url, self.rl_lastfm, retries=2)
            if isinstance(data, dict) and data.get("error") == 29 and attempt < 2:
                time.sleep(backoff)
                backoff *= 2
                continue
            if isinstance(data, dict) and data.get("error") in (10, 26):
                raise RuntimeError(f"Last.fm API key rejected (error {data.get('error')}): {data.get('message')}")
            if data is not None:
                self.cache.set(ck, data)
            return data
        return None

    @staticmethod
    def best_lastfm_image(images: Any) -> str:
        if not isinstance(images, list):
            return ""
        pref = ["mega", "extralarge", "large", "medium", "small"]
        by_size: Dict[str, str] = {}
        for img in images:
            if isinstance(img, dict):
                sz = str(img.get("size") or "").lower()
                u = str(img.get("#text") or "").strip()
                if u and not is_placeholder_image_url(u):
                    by_size[sz] = u
        for sz in pref:
            if sz in by_size:
                return by_size[sz]
        for u in by_size.values():
            return u
        return ""

    def lastfm_track_info(self, artist: str, track: str) -> Optional[Dict[str, Any]]:
        if not artist or not track:
            return None
        data = self.lastfm_call("track.getInfo", {"artist": artist, "track": track, "autocorrect": "1"})
        if not isinstance(data, dict) or "track" not in data:
            return None
        tr = data["track"]
        ret_title = str(tr.get("name") or "")
        ret_artist = str((tr.get("artist") or {}).get("name") or "")
        alb_obj = tr.get("album") or {}
        alb_title = str(alb_obj.get("title") or "").strip()
        alb_artist = str(alb_obj.get("artist") or ret_artist).strip()
        alb_mbid = str(alb_obj.get("mbid") or "").strip()
        tr_mbid = str(tr.get("mbid") or "").strip()
        cover_url = self.best_lastfm_image(alb_obj.get("image"))
        year: Optional[int] = None

        # Fetch album.getInfo when album exists (may provide releasedate, mbid, higher-res cover)
        if alb_title and alb_artist:
            ainfo = self.lastfm_call("album.getInfo", {"artist": alb_artist, "album": alb_title, "autocorrect": "1"})
            if isinstance(ainfo, dict) and isinstance(ainfo.get("album"), dict):
                aobj = ainfo["album"]
                if not alb_mbid:
                    alb_mbid = str(aobj.get("mbid") or "").strip()
                hi_img = self.best_lastfm_image(aobj.get("image"))
                if hi_img:
                    cover_url = hi_img
                # Only trust explicit releasedate, NEVER wiki.published (wiki edit timestamp!)
                year = parse_year(aobj.get("releasedate"))

        return {
            "artist": ret_artist,
            "title": ret_title,
            "album": alb_title,
            "year": year,
            "cover_url": cover_url,
            "track_mbid": tr_mbid,
            "album_mbid": alb_mbid,
            "listeners": int(tr.get("listeners") or 0),
            "source": "lastfm",
        }

    def lastfm_track_search(self, artist: str, track: str) -> Optional[Dict[str, Any]]:
        if not track:
            return None
        data = self.lastfm_call("track.search", {"track": track, "artist": artist, "limit": "5"})
        matches = ((((data or {}).get("results") or {}).get("trackmatches") or {}).get("track")) or []
        if isinstance(matches, dict):
            matches = [matches]
        best_cand = None
        best_score = 0.0
        for m in matches:
            ma = str(m.get("artist") or "")
            mt = str(m.get("name") or "")
            sa = text_similarity(artist, ma) if artist else 0.7
            st = text_similarity(track, mt)
            score = 0.45 * sa + 0.55 * st
            if sa >= 0.72 and st >= 0.75 and score > best_score:
                best_score = score
                best_cand = (ma, mt)
        if best_cand:
            return self.lastfm_track_info(best_cand[0], best_cand[1])
        return None

    def musicbrainz_lookup(self, artist: str, title: str, album_mbid: str = "", track_mbid: str = "") -> Optional[Dict[str, Any]]:
        if self.lastfm_only:
            return None
        ck = f"mb:{album_mbid}:{track_mbid}:{norm_text(artist)}:{norm_text(title)}"
        cached = self.cache.get(ck)
        if cached is not None:
            return cached or None

        result: Optional[Dict[str, Any]] = None

        # 1. Direct release MBID lookup if provided by Last.fm
        if album_mbid:
            url = f"{MB_API_URL}/release/{urllib.parse.quote(album_mbid)}?inc=release-groups&fmt=json"
            data = self._http_get_json(url, self.rl_mb, retries=2)
            if isinstance(data, dict) and data.get("title"):
                rg = data.get("release-group") or {}
                sec_types = [s.lower() for s in (rg.get("secondary-types") or [])]
                is_comp = ("compilation" in sec_types) or is_compilation_album(data.get("title", ""))
                yr = parse_year(rg.get("first-release-date")) or parse_year(data.get("date"))
                if not is_comp and yr:
                    cover_url = f"{CAA_API_URL}/release/{album_mbid}/front-500"
                    result = {
                        "album": str(data.get("title") or "").strip(),
                        "year": yr,
                        "cover_url": cover_url,
                        "release_mbid": album_mbid,
                        "source": "musicbrainz",
                    }

        # 2. Recording search fallback on MusicBrainz
        if result is None and artist and title:
            q = f'recording:"{title}" AND artist:"{artist}"'
            url = f"{MB_API_URL}/recording?query={urllib.parse.quote(q)}&limit=8&fmt=json"
            data = self._http_get_json(url, self.rl_mb, retries=2)
            recs = (data or {}).get("recordings") or []
            candidates: List[Tuple[int, int, str, str]] = []  # (penalty, year, album_title, release_id)
            for r in recs:
                rtitle = str(r.get("title") or "")
                ac_names = " ".join(
                    str((ac.get("artist") or {}).get("name") or ac.get("name") or "")
                    for ac in (r.get("artist-credit") or [])
                    if isinstance(ac, dict)
                )
                if text_similarity(title, rtitle) < 0.72:
                    continue
                if text_similarity(artist, ac_names) < 0.60 and norm_text(artist) not in norm_text(ac_names):
                    continue
                for rel in (r.get("releases") or []):
                    rel_title = str(rel.get("title") or "").strip()
                    rel_id = str(rel.get("id") or "").strip()
                    rel_status = str(rel.get("status") or "").lower()
                    rg = rel.get("release-group") or {}
                    prim = str(rg.get("primary-type") or "").lower()
                    secs = [s.lower() for s in (rg.get("secondary-types") or [])]
                    yr = parse_year(rel.get("date"))
                    if not rel_title or not yr:
                        continue
                    is_comp = ("compilation" in secs) or is_compilation_album(rel_title)
                    penalty = 0
                    if rel_status != "official":
                        penalty += 5
                    if is_comp:
                        penalty += 10
                    if prim not in ("album", "single", "ep"):
                        penalty += 3
                    candidates.append((penalty, yr, rel_title, rel_id))

            if candidates:
                candidates.sort(key=lambda x: (x[0], x[1]))
                pen, yr, alb, rid = candidates[0]
                if pen < 10:
                    result = {
                        "album": alb,
                        "year": yr,
                        "cover_url": f"{CAA_API_URL}/release/{rid}/front-500" if rid else "",
                        "release_mbid": rid,
                        "source": "musicbrainz",
                    }

        self.cache.set(ck, result or {})
        return result

    def itunes_search(self, artist: str, title: str, remix_clause: str = "") -> Optional[Dict[str, Any]]:
        if self.lastfm_only or not title:
            return None
        term = f"{artist} {title} {remix_clause}".strip()
        ck = f"itunes:{norm_text(term)}:{norm_text(remix_clause)}"
        cached = self.cache.get(ck)
        if cached is not None:
            return cached or None

        params = urllib.parse.urlencode({"term": term, "media": "music", "entity": "song", "limit": "12"})
        data = self._http_get_json(f"{ITUNES_API_URL}?{params}", self.rl_itunes, retries=2)
        items = (data or {}).get("results") or []

        remix_tokens = [w for w in norm_text(remix_clause).split() if len(w) >= 3 and w not in ("the", "and")]
        best = None
        best_key = None

        for it in items:
            ia = str(it.get("artistName") or "")
            ititle = str(it.get("trackName") or "")
            ialb = str(it.get("collectionName") or "").strip()
            iyr = parse_year(it.get("releaseDate"))
            art100 = str(it.get("artworkUrl100") or "").strip()
            if not ialb or not iyr:
                continue

            # Artist check
            na, nia = norm_text(artist, True), norm_text(ia, True)
            artist_ok = (not na) or (na in nia) or (nia in na) or (text_similarity(na, nia) >= 0.72)
            if not artist_ok:
                continue

            # Title check
            n_base = norm_text(title)
            n_ititle = norm_text(ititle)
            if n_base not in n_ititle and text_similarity(n_base, n_ititle) < 0.72:
                continue

            # If probing for an official remix, the iTunes track or album MUST match remix tokens!
            if remix_clause:
                haystack = norm_text(f"{ititle} {ialb} {ia}")
                if not remix_tokens:
                    continue
                matched_toks = sum(1 for tok in remix_tokens if tok in haystack)
                if matched_toks < len(remix_tokens):
                    continue
            else:
                # Avoid picking a remix when searching for the base track!
                if re.search(r"(?i)\b(remix|rmx|bootleg|karaoke|tribute|cover|lullaby)\b", ititle):
                    continue

            if re.search(r"(?i)\b(karaoke|tribute|made\s+famous\s+by|instrumental\s+tribute)\b", f"{ia} {ititle} {ialb}"):
                continue

            comp_pen = 1 if is_compilation_album(ialb) else 0
            # Prefer non-compilation, then Studio Album/Single/EP with earliest release year
            cover_hi = re.sub(r"100x100bb\.", "600x600bb.", art100) if art100 else ""
            # Clean trailing " - Single" / " - EP" only? Actually keep " - EP" / strip " - Single" cleanly or preserve official name
            clean_alb = re.sub(r"\s*-\s*Single\s*$", "", ialb, flags=re.I).strip() or ialb
            cand_key = (comp_pen, iyr, -len(cover_hi))
            if best_key is None or cand_key < best_key:
                best_key = cand_key
                best = {
                    "artist": ia,
                    "title": ititle,
                    "album": clean_alb,
                    "raw_album": ialb,
                    "year": iyr,
                    "cover_url": cover_hi,
                    "is_compilation": bool(comp_pen),
                    "source": "itunes",
                }

        if best and best["is_compilation"]:
            # Only keep compilation if nothing better exists, flagged transparently
            pass

        self.cache.set(ck, best or {})
        return best


def verify_remix_match(ret_title: str, ret_album: str, ret_artist: str, base_title: str, remix_clause: str) -> bool:
    """Confirm returned track/album genuinely matches the requested official remix (not autocorrected original)."""
    if not remix_clause:
        return False
    hay = norm_text(f"{ret_title} {ret_album} {ret_artist}")
    if norm_text(base_title) not in norm_text(ret_title) and text_similarity(base_title, ret_title) < 0.65:
        return False
    tokens = [w for w in norm_text(remix_clause).split() if len(w) >= 3 and w not in ("the", "and")]
    if not tokens:
        return False
    return all(tok in hay for tok in tokens)


def resolve_single_identity(client: MetadataClient, ident: Dict[str, Any]) -> Dict[str, Any]:
    """
    Two-stage metadata resolver:
      Stage 1 (if official_remix_clause present): probe for an OFFICIAL Single/EP/Remix Album.
      Stage 2: clean base track lookup (Last.fm primary + MusicBrainz/iTunes complement).
    """
    primary = ident["primary_artist"]
    secondary = ident["secondary_artist"]
    full_artist = ident["raw_artist"]
    base_title = ident["base_title"]
    remix_clause = ident["official_remix_clause"]
    unofficial_clause = ident["unofficial_remix_clause"]

    if not base_title or (not primary and not full_artist):
        return {"status": "NO_MATCH", "reason": "No se pudo extraer Artista y Título utilizables"}

    # --- STAGE 1: Official Remix Probe ---
    if remix_clause and not unofficial_clause:
        remix_query_title = f"{base_title} ({remix_clause})"
        lfm_remix = None
        for a_cand in [primary, full_artist, secondary]:
            if not a_cand:
                continue
            cand = client.lastfm_track_info(a_cand, remix_query_title)
            if cand and verify_remix_match(cand["title"], cand["album"], cand["artist"], base_title, remix_clause):
                lfm_remix = cand
                break

        it_remix = client.itunes_search(primary or full_artist, base_title, remix_clause=remix_clause)

        # Accept official remix if we have a real album + (cover or year) verified as official remix
        if lfm_remix and lfm_remix.get("album") and not is_compilation_album(lfm_remix["album"]):
            album = lfm_remix["album"]
            year = lfm_remix["year"]
            cover_url = lfm_remix["cover_url"]
            sources = ["lastfm"]
            if it_remix and not it_remix.get("is_compilation"):
                if not year and it_remix.get("year"):
                    year = it_remix["year"]
                    sources.append("itunes(year)")
                if not cover_url and it_remix.get("cover_url"):
                    cover_url = it_remix["cover_url"]
                    sources.append("itunes(cover)")
            if not year:
                mb = client.musicbrainz_lookup(primary, remix_query_title, album_mbid=lfm_remix.get("album_mbid", ""))
                if mb:
                    if not year and mb.get("year"):
                        year = mb["year"]
                        sources.append("musicbrainz(year)")
                    if not cover_url and mb.get("cover_url"):
                        cover_url = mb["cover_url"]
                        sources.append("caa(cover)")
            if album and (cover_url or year):
                return {
                    "status": "MATCHED",
                    "match_type": "OFFICIAL_REMIX",
                    "matched_artist": lfm_remix["artist"],
                    "matched_title": lfm_remix["title"],
                    "album": album,
                    "year": year,
                    "cover_url": cover_url,
                    "sources": "+".join(sources),
                    "is_compilation": False,
                    "confidence": "HIGH" if (year and cover_url) else "MEDIUM",
                }

        # iTunes verified official remix Single/EP/Album (common for newer Latin/Club remixes missing on Last.fm)
        if it_remix and not it_remix.get("is_compilation") and it_remix.get("album") and (it_remix.get("cover_url") or it_remix.get("year")):
            return {
                "status": "MATCHED",
                "match_type": "OFFICIAL_REMIX",
                "matched_artist": it_remix["artist"],
                "matched_title": it_remix["title"],
                "album": it_remix["album"],
                "year": it_remix["year"],
                "cover_url": it_remix["cover_url"],
                "sources": "lastfm(probe)+itunes(official_remix)",
                "is_compilation": False,
                "confidence": "HIGH" if (it_remix.get("year") and it_remix.get("cover_url")) else "MEDIUM",
            }

    # --- STAGE 2: Clean Base Track Resolution ---
    is_fallback_from_remix = bool(remix_clause or unofficial_clause)
    lfm = None
    artist_candidates = []
    for a in [primary, full_artist, secondary]:
        if a and norm_text(a) not in {norm_text(x) for x in artist_candidates}:
            artist_candidates.append(a)

    for a_cand in artist_candidates:
        cand = client.lastfm_track_info(a_cand, base_title)
        if cand and (
            text_similarity(base_title, cand["title"]) >= 0.72
            or norm_text(base_title) in norm_text(cand["title"])
        ):
            lfm = cand
            break

    if lfm is None:
        lfm = client.lastfm_track_search(primary or full_artist, base_title)

    album = (lfm or {}).get("album") or ""
    year = (lfm or {}).get("year")
    cover_url = (lfm or {}).get("cover_url") or ""
    matched_artist = (lfm or {}).get("artist") or primary or full_artist
    matched_title = (lfm or {}).get("title") or base_title
    sources: List[str] = ["lastfm"] if lfm else []
    comp_flag = is_compilation_album(album)

    # Complement via MusicBrainz / Cover Art Archive / iTunes when Last.fm omits year, cover, or returns compilation
    needs_complement = (not album) or (not year) or (not cover_url) or comp_flag
    if needs_complement and not client.lastfm_only:
        mb = client.musicbrainz_lookup(
            matched_artist or primary,
            base_title,
            album_mbid=(lfm or {}).get("album_mbid", "") if not comp_flag else "",
            track_mbid=(lfm or {}).get("track_mbid", ""),
        )
        if mb:
            if (not album or comp_flag) and mb.get("album"):
                album = mb["album"]
                comp_flag = is_compilation_album(album)
                sources.append("musicbrainz(album)")
            if not year and mb.get("year"):
                year = mb["year"]
                sources.append("musicbrainz(year)")
            if not cover_url and mb.get("cover_url"):
                cover_url = mb["cover_url"]
                sources.append("caa(cover)")

        still_needs = (not album) or (not year) or (not cover_url) or comp_flag
        if still_needs:
            it = client.itunes_search(primary or full_artist, base_title)
            if not it and secondary:
                it = client.itunes_search(secondary, base_title)
            if it:
                if (not album or comp_flag) and it.get("album") and not it.get("is_compilation"):
                    album = it["album"]
                    comp_flag = False
                    sources.append("itunes(album)")
                elif not album and it.get("album"):
                    album = it["album"]
                    comp_flag = bool(it.get("is_compilation"))
                    sources.append("itunes(album)")
                if not year and it.get("year"):
                    year = it["year"]
                    sources.append("itunes(year)")
                if (not cover_url or (comp_flag is False and "itunes(album)" in sources)) and it.get("cover_url"):
                    cover_url = it["cover_url"]
                    sources.append("itunes(cover)")
                if not lfm:
                    matched_artist = it["artist"]
                    matched_title = it["title"]

    if not album and not year and not cover_url:
        return {"status": "NO_MATCH", "reason": "Sin resultados confiables en Last.fm / fuentes complementarias"}

    match_type = "BASE_TRACK_FALLBACK" if is_fallback_from_remix else "EXACT_ORIGINAL"
    confidence = "HIGH"
    if comp_flag or is_fallback_from_remix or not lfm:
        confidence = "MEDIUM"
    if not album and not cover_url:
        confidence = "LOW"

    return {
        "status": "MATCHED",
        "match_type": match_type,
        "matched_artist": matched_artist,
        "matched_title": matched_title,
        "album": album,
        "year": year,
        "cover_url": cover_url,
        "sources": "+".join(dict.fromkeys(sources)),
        "is_compilation": comp_flag,
        "confidence": confidence,
    }


def download_and_normalize_cover(
    url: str,
    covers_dir: Path,
    cover_cache_dir: Path,
    max_size: int = 600,
) -> Optional[Dict[str, Any]]:
    """Download cover image once, validate bytes, normalize to CDJ-safe baseline JPEG (<= max_size)."""
    if is_placeholder_image_url(url):
        return None
    covers_dir.mkdir(parents=True, exist_ok=True)
    cover_cache_dir.mkdir(parents=True, exist_ok=True)

    url_hash = hashlib.sha256(f"{url}|max={max_size}".encode("utf-8")).hexdigest()[:24]
    cached_jpg = cover_cache_dir / f"{url_hash}.jpg"
    if cached_jpg.is_file() and cached_jpg.stat().st_size > 1024:
        staged = covers_dir / f"{url_hash}.jpg"
        if not staged.is_file():
            shutil.copy2(cached_jpg, staged)
        return {"staged_path": str(staged), "bytes": staged.stat().st_size, "mime": "image/jpeg"}

    ssl_ctx = build_ssl_context()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20, context=ssl_ctx) as resp:
            raw = resp.read()
    except Exception:
        return None

    if len(raw) < 512:
        return None
    # Verify real image magic bytes (JPEG, PNG, WebP, GIF)
    is_img = (
        raw[:3] == b"\xff\xd8\xff"
        or raw[:8] == b"\x89PNG\r\n\x1a\n"
        or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
        or raw[:6] in (b"GIF87a", b"GIF89a")
    )
    if not is_img:
        return None

    # Normalize via ffmpeg to baseline JPEG <= max_size x max_size (CDJ / Rekordbox / Serato safe!)
    with tempfile.TemporaryDirectory(prefix="dj_cov_norm_") as td:
        raw_p = Path(td) / "raw.img"
        out_p = Path(td) / "norm.jpg"
        raw_p.write_bytes(raw)
        cmd = [
            FFMPEG_BIN, "-y", "-v", "error",
            "-i", str(raw_p),
            "-vf", f"scale='min({max_size},iw)':'min({max_size},ih)':force_original_aspect_ratio=decrease",
            "-pix_fmt", "yuvj420p",
            "-q:v", "3",
            "-frames:v", "1",
            str(out_p),
        ]
        res = subprocess.run(cmd, capture_output=True)
        if res.returncode == 0 and out_p.is_file() and out_p.stat().st_size > 512:
            shutil.copy2(out_p, cached_jpg)
        elif raw[:3] == b"\xff\xd8\xff":
            cached_jpg.write_bytes(raw)
        else:
            return None

    staged = covers_dir / f"{url_hash}.jpg"
    shutil.copy2(cached_jpg, staged)
    return {"staged_path": str(staged), "bytes": staged.stat().st_size, "mime": "image/jpeg"}


def compute_qa_flags(rec: Dict[str, Any], res: Dict[str, Any]) -> List[str]:
    flags: List[str] = []
    rel = rec["rel_path"]
    old_yr = parse_year(rec["year"])
    new_yr = res.get("year")

    if res.get("is_compilation"):
        flags.append("POSSIBLE_COMPILATION_ALBUM")
    if res.get("match_type") == "BASE_TRACK_FALLBACK":
        flags.append("REMIX_FALLBACK_TO_ORIGINAL")
    if old_yr and new_yr and abs(old_yr - new_yr) >= 4:
        flags.append(f"YEAR_DRIFT({old_yr}->{new_yr})")
    if new_yr:
        if any(k in rel for k in ("02_Reggaeton_Old_School", "02_Hip_Hop_y_RnB_Throwbacks")) and new_yr >= 2018:
            flags.append(f"ERA_MISMATCH_OLD_SCHOOL_VS_{new_yr}")
        if any(k in rel for k in ("01_Reggaeton_Actual", "01_Hip_Hop_Actual")) and new_yr < 2012:
            flags.append(f"ERA_MISMATCH_ACTUAL_VS_{new_yr}")
    if rec["album"] and is_pool_junk_album(rec["album"]):
        flags.append("EXISTING_ALBUM_IS_POOL_JUNK")
    return flags


def main() -> None:
    global FFMPEG_BIN

    parser = argparse.ArgumentParser(
        description="DJ Metadata Enricher — Phase 1 read-only Last.fm metadata resolver & cover stager."
    )
    parser.add_argument("--target", required=True, help="Target music library directory (read-only).")
    parser.add_argument("--out", required=True, help="Output work directory outside --target for enrichment_plan.json/csv and staged covers.")
    parser.add_argument("--api-key", default="", help="Optional Last.fm API key override (defaults to LASTFM_API_KEY env or ~/.dj-skills/config.json).")
    parser.add_argument("--cache-db", default="", help="Optional SQLite cache path (default: ~/.dj-skills/cache/metadata_cache.sqlite).")
    parser.add_argument("--max-cover-size", type=int, default=600, help="Max cover art dimension in pixels (default: 600, CDJ-safe JPEG baseline).")
    parser.add_argument("--include-revision", action="store_true", help="Also scan tracks inside _REVISION/ (skipped by default).")
    parser.add_argument("--skip-dj-tools", action="store_true", help="Skip 12_DJ_Tools/01_Acapellas and 02_Instrumentals too.")
    parser.add_argument("--lastfm-only", action="store_true", help="Use strictly Last.fm API without MusicBrainz/iTunes year & cover complements.")
    parser.add_argument("--limit", type=int, default=0, help="Optional limit of tracks to process (0 = all, useful for quick testing).")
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

    api_key, key_source = resolve_api_key(args.api_key)
    if not api_key:
        sdir = Path(__file__).resolve().parent.parent
        raise SystemExit(
            "ERROR: No Last.fm API key configured.\n"
            "1. Create a free API key at: https://www.last.fm/api/account/create\n"
            f'2. Run: python3 "{sdir / "scripts" / "config_lastfm.py"}" set --prompt\n'
            "   or export LASTFM_API_KEY in your environment."
        )

    found_ffmpeg = find_ffmpeg()
    if not found_ffmpeg:
        raise SystemExit("ERROR: 'ffmpeg' not found in PATH. Required to normalize covers to CDJ-safe baseline JPEG.")
    FFMPEG_BIN = found_ffmpeg

    base_cache_dir = Path(os.environ.get("DJ_SKILLS_CONFIG_DIR", "") or (Path.home() / ".dj-skills")).expanduser().resolve() / "cache"
    cache_db_path = Path(args.cache_db).expanduser().resolve() if args.cache_db else (base_cache_dir / "metadata_cache.sqlite")
    cover_cache_dir = base_cache_dir / "covers"

    out_dir.mkdir(parents=True, exist_ok=True)
    covers_staged_dir = out_dir / "covers_staged"

    cache = SQLiteCache(cache_db_path)
    client = MetadataClient(api_key=api_key, cache=cache, lastfm_only=args.lastfm_only)

    ok_key, msg_key = client.verify_lastfm_key()
    if not ok_key:
        cache.close()
        raise SystemExit(f"ERROR validating Last.fm API key ({key_source}): {msg_key}")

    # Walk target safely
    supported_files: List[Path] = []
    skipped_revision = 0
    skipped_wav: List[str] = []

    for root, dirs, files in os.walk(target_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS)
        rel_root = Path(root).relative_to(target_dir)
        if not args.include_revision and rel_root.parts and rel_root.parts[0] == "_REVISION":
            skipped_revision += sum(1 for fn in files if not fn.startswith(".") and Path(fn).suffix.lower() in SUPPORTED_EXTS)
            dirs[:] = []
            continue
        root_p = Path(root)
        for fn in sorted(files):
            if fn.startswith("."):
                continue
            p = root_p / fn
            ext = p.suffix.lower()
            if ext in SUPPORTED_EXTS:
                supported_files.append(p)
            elif ext in UNSUPPORTED_AUDIO_EXTS:
                skipped_wav.append(p.relative_to(target_dir).as_posix())

    if args.limit and args.limit > 0:
        supported_files = supported_files[:args.limit]

    print(f"Resolving metadata for {len(supported_files)} tracks in {target_dir} (read-only)...")
    if skipped_revision:
        print(f"  Skipped {skipped_revision} tracks inside _REVISION/ (pass --include-revision to include them).")
    if skipped_wav:
        print(f"  Skipped {len(skipped_wav)} WAV/unsupported audio files (reported in plan).")

    # Deduplicate identity lookups within this run
    memo_resolutions: Dict[str, Dict[str, Any]] = {}
    memo_covers: Dict[str, Optional[Dict[str, Any]]] = {}
    plan_tracks: List[Dict[str, Any]] = []

    try:
        for idx, p in enumerate(supported_files, 1):
            rec = read_track_metadata(p, target_dir)
            rel = rec["rel_path"]

            # Skip 12_DJ_Tools Acapellas/Instrumentals if requested
            if args.skip_dj_tools and Path(rel).parts and Path(rel).parts[0] == "12_DJ_Tools":
                plan_tracks.append({
                    "id": idx,
                    **rec,
                    "status": "SKIP_NON_CATALOG",
                    "match_type": "SKIP_DJ_TOOLS",
                    "confidence": "SKIP",
                    "reason": "Omitido por --skip-dj-tools",
                    "parsed": {},
                    "proposed": {},
                    "qa_flags": [],
                })
                continue

            non_cat = detect_non_catalog_reason(rel, rec["filename"])
            if non_cat:
                plan_tracks.append({
                    "id": idx,
                    **rec,
                    "status": "SKIP_NON_CATALOG",
                    "match_type": "SKIP_NON_CATALOG",
                    "confidence": "SKIP",
                    "reason": non_cat,
                    "parsed": {},
                    "proposed": {},
                    "qa_flags": [],
                })
                continue

            ident = parse_track_identity(rec["filename"], rec["artist"], rec["title"])
            dedup_key = "|".join([
                norm_text(ident["primary_artist"]),
                norm_text(ident["base_title"]),
                norm_text(ident["official_remix_clause"]),
                "U" if ident["unofficial_remix_clause"] else "O",
            ])

            if dedup_key not in memo_resolutions:
                memo_resolutions[dedup_key] = resolve_single_identity(client, ident)
            res = dict(memo_resolutions[dedup_key])

            if res.get("status") != "MATCHED":
                plan_tracks.append({
                    "id": idx,
                    **rec,
                    "status": "NO_MATCH",
                    "match_type": "NO_MATCH",
                    "confidence": "LOW",
                    "reason": res.get("reason", "No match"),
                    "parsed": ident,
                    "proposed": {},
                    "qa_flags": [],
                })
                continue

            qa_flags = compute_qa_flags(rec, res)
            conf = res["confidence"]
            # Downgrade HIGH -> MEDIUM if serious QA flag was triggered
            if conf == "HIGH" and any(
                f.startswith(("ERA_MISMATCH", "YEAR_DRIFT", "POSSIBLE_COMPILATION")) for f in qa_flags
            ):
                conf = "MEDIUM"

            # Download & normalize cover once per unique URL
            cover_url = res.get("cover_url") or ""
            staged_cover: Optional[Dict[str, Any]] = None
            if cover_url:
                if cover_url not in memo_covers:
                    memo_covers[cover_url] = download_and_normalize_cover(
                        cover_url, covers_staged_dir, cover_cache_dir, max_size=args.max_cover_size
                    )
                staged_cover = memo_covers[cover_url]

            plan_tracks.append({
                "id": idx,
                **rec,
                "status": "PROPOSED",
                "match_type": res["match_type"],
                "confidence": conf,
                "reason": res.get("sources", ""),
                "parsed": ident,
                "proposed": {
                    "matched_artist": res.get("matched_artist", ""),
                    "matched_title": res.get("matched_title", ""),
                    "album": res.get("album", ""),
                    "year": str(res["year"]) if res.get("year") else "",
                    "cover_url": cover_url,
                    "staged_cover_path": staged_cover["staged_path"] if staged_cover else "",
                    "staged_cover_bytes": staged_cover["bytes"] if staged_cover else 0,
                    "sources": res.get("sources", ""),
                },
                "current_album_is_pool_junk": is_pool_junk_album(rec["album"]),
                "qa_flags": qa_flags,
            })

            if idx % 25 == 0 or idx == len(supported_files):
                print(
                    f"  Progress: {idx}/{len(supported_files)} | unique_queries={len(memo_resolutions)} "
                    f"({time.time() - t0:.1f}s)",
                    flush=True,
                )
    finally:
        cache.close()

    status_counts = dict(Counter(t["status"] for t in plan_tracks))
    conf_counts = dict(Counter(t["confidence"] for t in plan_tracks))
    match_counts = dict(Counter(t["match_type"] for t in plan_tracks))

    summary = {
        "resolved_at": datetime.now().isoformat(timespec="seconds"),
        "target_dir": str(target_dir),
        "elapsed_seconds": round(time.time() - t0, 1),
        "lastfm_only": args.lastfm_only,
        "total_supported_scanned": len(plan_tracks),
        "unique_queries_resolved": len(memo_resolutions),
        "skipped_revision_tracks": skipped_revision,
        "skipped_wav_or_other": len(skipped_wav),
        "status_counts": status_counts,
        "confidence_counts": conf_counts,
        "match_type_counts": match_counts,
        "tracks_with_staged_cover": sum(1 for t in plan_tracks if t.get("proposed", {}).get("staged_cover_path")),
        "tracks_with_year": sum(1 for t in plan_tracks if t.get("proposed", {}).get("year")),
        "tracks_with_album": sum(1 for t in plan_tracks if t.get("proposed", {}).get("album")),
        "tracks_with_serato_geob": sum(1 for t in plan_tracks if t.get("has_serato_geob")),
        "tracks_with_qa_flags": sum(1 for t in plan_tracks if t.get("qa_flags")),
    }

    plan_json = out_dir / "enrichment_plan.json"
    plan_json.write_text(
        json.dumps({
            "summary": summary,
            "skipped_wav_or_other": skipped_wav,
            "tracks": plan_tracks,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    plan_csv = out_dir / "enrichment_plan.csv"
    csv_fields = [
        "id", "rel_path", "status", "match_type", "confidence",
        "current_album", "proposed_album", "current_year", "proposed_year",
        "current_has_cover", "proposed_has_cover", "sources", "qa_flags", "reason",
    ]
    with open(plan_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=csv_fields)
        w.writeheader()
        for t in plan_tracks:
            pr = t.get("proposed") or {}
            w.writerow({
                "id": t["id"],
                "rel_path": t["rel_path"],
                "status": t["status"],
                "match_type": t["match_type"],
                "confidence": t["confidence"],
                "current_album": t.get("album", ""),
                "proposed_album": pr.get("album", ""),
                "current_year": t.get("year", ""),
                "proposed_year": pr.get("year", ""),
                "current_has_cover": t.get("has_cover", False),
                "proposed_has_cover": bool(pr.get("staged_cover_path")),
                "sources": pr.get("sources", ""),
                "qa_flags": "; ".join(t.get("qa_flags") or []),
                "reason": t.get("reason", ""),
            })

    print("\n=== PHASE 1 METADATA RESOLUTION SUMMARY (READ-ONLY) ===")
    for k, v in summary.items():
        print(f"  {k:30s}: {v}")
    print(f"\nSaved:\n  - {plan_json}\n  - {plan_csv}")


if __name__ == "__main__":
    main()
