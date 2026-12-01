# DJ Open Format Music Curator — Portal DJ (Agent Skill)

Skill perteneciente al monorepo [**Portal DJ — DJ Skills**](../../README.md) (`github.com/portaldj/dj-skills`) para agentes de IA (**Google Antigravity**, **Claude Code**, **OpenAI Codex**, **Cursor**, **Gemini CLI** y cualquier runtime compatible con [Agent Skills](https://agentskills.io)).

Transforma carpetas desorganizadas de música DJ en una librería profesional **Open Format** lista para cabina (**Rekordbox, Serato DJ Pro, VirtualDJ, Engine DJ**). Una vez instalada globalmente, se invoca desde cualquier carpeta con:

```text
/dj-open-format-music-curator /ruta/a/tu/carpeta-de-musica
```

---

## Qué hace esta skill

1. **Preflight multiplataforma (`check_env.py`)**: valida Python 3.9+, `mutagen`, `ffmpeg` y la carpeta objetivo antes de tocar nada.
2. **Fase 1A — Auditoría forense solo lectura (`audit_library.py`)**:
   - Inventaria todos los formatos de audio (`.mp3`, `.m4a`, `.mp4`, `.flac`, `.wav`, `.aif`, `.aiff`, `.ogg`, `.opus`, `.aac`, `.wma`), omitiendo directorios de sistema (`.Spotlight-V100`, `.Trashes`, `__MACOSX`, `$RECYCLE.BIN`, `System Volume Information`).
   - Escanea el **MD5 del stream de audio comprimido** en toda la librería para hallar duplicados bit-idénticos aunque tengan distinto nombre, pool o tags.
   - Verifica candidatos re-codificados y pares **Clean vs Dirty** mediante **envolvente PCM en 3 ventanas** (inicio 0–15 s, centro y últimos 15 s).
   - Detecta tags faltantes, carátulas incrustadas, versión ID3 y frames **Serato `GEOB`** (cues/beatgrids).
3. **Fase 1B — Organización no destructiva + QA (`organize_library.py`)**:
   - Clasifica en la taxonomía Open Format aprobada de **12 categorías / 43 subcarpetas + `_REVISION`** (máximo 2 niveles, cero carpetas vacías, cero eliminaciones).
   - Aplica prioridad **Dirty sobre Clean** solo en ediciones exactas equivalentes.
   - Genera manifiestos completos `JSON` y `CSV` fuera de la carpeta de música con soporte de **rollback 100% reversible**.
4. **Punto de control obligatorio**: se detiene y entrega un informe completo con conteos, ejemplos por carpeta, casos Clean/Dirty y casos dudosos antes de tocar metadatos o carátulas.
5. **Fase 2 — Eliminación segura de carátulas incrustadas (`strip_covers_safe.py`)** *(solo tras aprobación expresa)*:
   - Prueba piloto aislada sobre copias temporales antes de tocar originales.
   - Respaldo previo obligatorio en bóveda deduplicada por SHA256 fuera de la carpeta de música (restauración 100% lossless).
   - Elimina únicamente `APIC` (MP3), `covr` (M4A/MP4) y `pictures` (FLAC), preservando **100% intactos** el audio (verificado por MD5/PCM), tags ID3/MP4 (`TSOP`, `TXXX`, BPM, Key, comentarios) y todos los frames **Serato `GEOB`**.

---

## Requisitos previos

- **Python 3.9+**
- **FFmpeg** en `PATH`:
  - **macOS:** `brew install ffmpeg`
  - **Linux (Debian/Ubuntu):** `sudo apt install ffmpeg`
  - **Linux (Fedora):** `sudo dnf install ffmpeg`
  - **Windows:** `winget install Gyan.FFmpeg` *(o `choco install ffmpeg`)*
- **`mutagen>=1.47.0`** *(el instalador crea automáticamente un `.venv` aislado si no está instalado)*.

---

## Instalación Global

### Opción 1 — Instalador del monorepo (recomendada)

**macOS / Linux:**
```bash
git clone https://github.com/portaldj/dj-skills.git
cd dj-skills
./install.sh --skill dj-open-format-music-curator
```

**Windows (PowerShell):**
```powershell
git clone https://github.com/portaldj/dj-skills.git
cd dj-skills
.\install.ps1 -Skill dj-open-format-music-curator
```

### Opción 2 — CLI estándar de Agent Skills (`npx skills`)

```bash
npx skills add portaldj/dj-skills -s dj-open-format-music-curator -g
```

Después de instalar vía `npx skills`, verifica dependencias con:

```bash
python3 ~/.agents/skills/dj-open-format-music-curator/scripts/check_env.py
```

---

## Cómo usarla

Reinicia tu agente si ya estaba abierto y ejecútala desde **cualquier carpeta**:

```text
/dj-open-format-music-curator /ruta/a/tu/carpeta-de-musica
```

### Ejemplos

- **macOS (carpeta local o USB):**
  ```text
  /dj-open-format-music-curator ~/Music/Pack_DJ_Abril
  /dj-open-format-music-curator "/Volumes/USB DJ/Descargas 2026"
  ```
- **Linux:**
  ```text
  /dj-open-format-music-curator ~/Musica/Pool_Noviembre
  ```
- **Windows:**
  ```text
  /dj-open-format-music-curator "D:\Musica\Pack Open Format"
  ```

---

## Reportes, respaldos y recuperación

Para nunca contaminar tu carpeta de música ni tu USB de cabina, los reportes y respaldos se guardan fuera de `<ruta>`:

- **Reportes, planes y manifiestos de rollback (Fase 1):** `~/.dj-open-format-curator/runs/<carpeta>_<fecha>/`
- **Bóveda lossless de carátulas (Fase 2):** `~/.dj-open-format-curator/backups/<carpeta>_<fecha>/cover_backup/`

**Deshacer una organización completa de Fase 1:**
```bash
python3 <SKILL_DIR>/scripts/organize_library.py rollback \
  --target "/ruta/a/tu/carpeta-de-musica" \
  --manifest "~/.dj-open-format-curator/runs/<run>/phase1_move_manifest.json"
```

**Restaurar carátulas incrustadas eliminadas en Fase 2:**
```bash
python3 <SKILL_DIR>/scripts/strip_covers_safe.py restore \
  --backup "~/.dj-open-format-curator/backups/<run>/cover_backup" \
  --all   # o --filter "Nombre del Artista"
```
