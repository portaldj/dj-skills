#!/usr/bin/env python3
"""
DJ Metadata Enricher — Secure Last.fm API Key Manager.

Stores the user's Last.fm API key OUTSIDE the repository and OUTSIDE any music
library (default: ~/.dj-skills/config.json with 0600 permissions on POSIX).
Also supports reading LASTFM_API_KEY from environment variables.

Never prints the full API key to stdout/stderr.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

LASTFM_API_URL = "https://ws.audioscrobbler.com/2.0/"
USER_AGENT = "PortalDJ-MetadataEnricher/1.0 (+https://github.com/portaldj/dj-skills)"


def config_path() -> Path:
    override = os.environ.get("DJ_SKILLS_CONFIG_DIR", "").strip()
    base = Path(override).expanduser().resolve() if override else (Path.home() / ".dj-skills")
    return base / "config.json"


def mask_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "*" * len(k)
    return f"{k[:4]}...{k[-4:]}"


def load_config() -> Dict[str, Any]:
    cfg_p = config_path()
    if not cfg_p.is_file():
        return {}
    try:
        return json.loads(cfg_p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def resolve_api_key(explicit_key: str = "") -> Tuple[str, str]:
    """Return (api_key, source) where source is 'cli', 'env', 'config_file', or 'missing'."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip(), "cli"
    env_k = os.environ.get("LASTFM_API_KEY", "").strip()
    if env_k:
        return env_k, "env"
    cfg = load_config()
    file_k = str(cfg.get("lastfm_api_key") or "").strip()
    if file_k:
        return file_k, "config_file"
    return "", "missing"


def save_api_key(api_key: str) -> Path:
    cfg_p = config_path()
    cfg_p.parent.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    cfg["lastfm_api_key"] = api_key.strip()
    cfg["lastfm_updated_at"] = datetime.now().isoformat(timespec="seconds")

    tmp = cfg_p.parent / f".config.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.replace(cfg_p)
    if os.name != "nt":
        os.chmod(cfg_p, 0o600)
    return cfg_p


def clear_api_key() -> bool:
    cfg_p = config_path()
    if not cfg_p.is_file():
        return False
    cfg = load_config()
    if "lastfm_api_key" not in cfg:
        return False
    cfg.pop("lastfm_api_key", None)
    cfg.pop("lastfm_updated_at", None)
    cfg_p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(cfg_p, 0o600)
    return True


def build_ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def verify_key_live(api_key: str, timeout: float = 10.0) -> Tuple[bool, str]:
    """Validate Last.fm API key with a lightweight read-only API call."""
    params = urllib.parse.urlencode({
        "method": "chart.gettoptracks",
        "limit": "1",
        "api_key": api_key,
        "format": "json",
    })
    url = f"{LASTFM_API_URL}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=build_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(data, dict) and "error" in data:
            code = data.get("error")
            msg = data.get("message", "Unknown Last.fm error")
            if code == 10:
                return False, "Last.fm rechazó la API key (Error 10: Invalid API key). Verifícala en https://www.last.fm/api/account/create"
            if code == 26:
                return False, "Last.fm indicó API key suspendida (Error 26)."
            if code == 29:
                return False, "Rate limit temporal excedido en Last.fm (Error 29). Reintenta en unos segundos."
            return False, f"Last.fm error {code}: {msg}"
        if isinstance(data, dict) and "tracks" in data:
            return True, "API key verificada correctamente contra Last.fm."
        return False, "Respuesta inesperada de Last.fm al verificar la API key."
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
            err = json.loads(body)
            if "error" in err:
                return False, f"Last.fm HTTP {exc.code} (error {err['error']}): {err.get('message', '')}"
        except Exception:
            pass
        return False, f"Error HTTP {exc.code} al conectar con Last.fm: {body[:160]}"
    except urllib.error.URLError as exc:
        return False, f"No se pudo conectar con Last.fm (red/DNS/SSL): {exc.reason}"
    except Exception as exc:
        return False, f"Error verificando API key: {type(exc).__name__}: {exc}"


def cmd_status(args: argparse.Namespace) -> None:
    key, source = resolve_api_key()
    verified: Optional[bool] = None
    verify_msg = ""
    if key and args.verify:
        verified, verify_msg = verify_key_live(key)

    report = {
        "configured": bool(key),
        "source": source,
        "masked_key": mask_key(key),
        "config_path": str(config_path()),
        "verified": verified,
        "verify_message": verify_msg,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("=== LAST.FM API KEY STATUS ===")
        print(f"  Configured : {'YES' if report['configured'] else 'NO'}")
        print(f"  Source     : {report['source']}")
        if report["masked_key"]:
            print(f"  Key        : {report['masked_key']}")
        print(f"  Config file: {report['config_path']}")
        if verified is not None:
            print(f"  Live check : {'OK' if verified else 'FAILED'} — {verify_msg}")
        if not key:
            print("\nPara configurarla:")
            print("  1. Crea tu API key gratuita en: https://www.last.fm/api/account/create")
            print(f'  2. Ejecuta: python3 "{Path(__file__).resolve()}" set --prompt')
            print("     o exporta LASTFM_API_KEY en tu shell.")

    if not key or (args.verify and not verified):
        raise SystemExit(1)


def cmd_set(args: argparse.Namespace) -> None:
    raw_key = ""
    if args.from_stdin:
        raw_key = sys.stdin.read().strip()
    elif args.api_key:
        raw_key = args.api_key.strip()
    elif args.prompt:
        print("Obtén tu API key gratuita de Last.fm en: https://www.last.fm/api/account/create")
        raw_key = getpass.getpass("Pega tu Last.fm API Key (entrada oculta): ").strip()
    else:
        raise SystemExit("Especifica --prompt, --from-stdin o --api-key <KEY>.")

    if len(raw_key) < 16 or not re.fullmatch(r"[A-Za-z0-9_-]+", raw_key):
        raise SystemExit(
            "Formato de API key inválido (debe ser una cadena alfanumérica de al menos 16 caracteres sin espacios)."
        )

    if not args.skip_verify:
        ok, msg = verify_key_live(raw_key)
        if not ok:
            raise SystemExit(f"VALIDACIÓN FALLIDA: {msg}")
        print(f"[OK] {msg}")

    saved_to = save_api_key(raw_key)
    print(f"[GUARDADO] Last.fm API key ({mask_key(raw_key)}) guardada de forma segura en: {saved_to}")


def cmd_clear(_args: argparse.Namespace) -> None:
    removed = clear_api_key()
    if removed:
        print(f"API key eliminada de {config_path()}.")
    else:
        print(f"No había ninguna API key guardada en {config_path()}.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="DJ Metadata Enricher — Secure Last.fm API key configuration."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="Check whether a Last.fm API key is configured.")
    p_st.add_argument("--verify", action="store_true", help="Test the configured API key live against Last.fm.")
    p_st.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_st.set_defaults(func=cmd_status)

    p_set = sub.add_parser("set", help="Save a Last.fm API key securely in ~/.dj-skills/config.json.")
    p_set.add_argument("--api-key", default="", help="API key string (prefer --prompt or --from-stdin to avoid shell history).")
    p_set.add_argument("--prompt", action="store_true", help="Prompt interactively with hidden input.")
    p_set.add_argument("--from-stdin", action="store_true", help="Read API key from stdin.")
    p_set.add_argument("--skip-verify", action="store_true", help="Save without making a live Last.fm verification call.")
    p_set.set_defaults(func=cmd_set)

    p_cl = sub.add_parser("clear", help="Remove saved Last.fm API key from ~/.dj-skills/config.json.")
    p_cl.set_defaults(func=cmd_clear)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
