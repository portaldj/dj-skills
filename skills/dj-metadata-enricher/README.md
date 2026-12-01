# DJ Metadata Enricher — Portal DJ (Parte 2)

Skill perteneciente al monorepo [**Portal DJ — DJ Skills**](../../README.md) (`github.com/portaldj/dj-skills`). Funciona como **Parte 2** de [`dj-open-format-music-curator`](../dj-open-format-music-curator/README.md) (o sobre cualquier librería musical de DJ).

Enriquece automáticamente **carátula**, **año** y **álbum** usando la **API de Last.fm** (con verificación complementaria gratuita en MusicBrainz / Cover Art Archive / iTunes cuando Last.fm omite año, portada o devuelve compilaciones), distinguiendo **remixes oficiales en Single/EP/Álbum** de **edits y bootlegs de pools DJ**, sin tocar jamás tus tags de cabina ni tus cues de Serato.

---

## Qué hace esta skill

1. **Configuración guiada o manual de tu API key de Last.fm (`config_lastfm.py`)**:
   - Se guarda de forma segura en `~/.dj-skills/config.json` (permisos `0600`) o se lee desde la variable de entorno `LASTFM_API_KEY`.
   - Se valida en vivo contra Last.fm antes de escanear la librería.
2. **Limpieza inteligente de queries + detección de Remixes Oficiales (`resolve_metadata.py`)**:
   - Limpia ruido de DJ pools (`Intro`, `Outro`, `Clean`, `Dirty`, `Short Edit`, `Quick Hit`, `Extended`, `ReDrum`, `DJ City`, `BPM Supreme`, Camelot/BPM `3A 99`, etc.) sin borrar subtítulos reales como `I'm Good (Blue)` o `(It Goes Like) Nanana`.
   - **Etapa 1 (Official Remix Probe):** Comprueba primero si un remix (ej. `(Tiësto Remix)`, `(Cedric Gervais Remix)`, `(PNAU Remix)`, `(Remix)`) corresponde a un **Single, EP o Álbum oficial** con su propia carátula y año.
   - **Etapa 2 (Base Track Fallback):** Si es un bootleg/rework de pool DJ o no existe edición comercial oficial del remix, resuelve al track original y lo marca claramente para tu revisión.
   - Evita álbumes recopilatorios basura (`Greatest Hits`, `Top 100`, `Now That's What I Call...`), omite automáticamente `_REVISION/`, `10_Transitions/`, `11_Mashups_y_Bootlegs/`, `12_DJ_Tools/03_Party_Breaks_y_Halloween` y archivos `.wav`.
   - Normaliza cada portada descargada a **JPEG baseline máx. 600×600**, ideal para **CDJ-2000NXS2, CDJ-3000, Rekordbox, Serato DJ Pro, VirtualDJ y Engine DJ**.
   - Caché SQLite persistente + deduplicación de versiones hermanas (`Original`, `Intro`, `Short Edit`, `Quick Hit`) para ahorrar hasta 70% de llamadas a la API.
3. **Punto de control obligatorio**: revisas el plan (`enrichment_plan.json` / `enrichment_plan.csv`) y eliges modo (`smart`, `fill-missing`, `overwrite`), campos y nivel de confianza antes de modificar ningún archivo.
4. **Escritura forense verificada + Rollback lossless (`apply_metadata_safe.py`)**:
   - Prueba piloto sobre copias temporales antes de tocar originales.
   - Respaldo completo en bóveda SHA256 fuera de la carpeta de música.
   - Actualiza **solo** `cover`, `year` y `album`, verificando audio MD5/PCM y **0 cambios** en `artist`, `title`, `genre`, `BPM`, `key`, `comments`, `TSOP` y **Serato `GEOB`**.

---

## Requisitos previos

- **Python 3.9+** + **`mutagen>=1.47.0`** *(mismo requisito que Parte 1; el instalador configura `.venv` automáticamente si falta)*
- **FFmpeg** en `PATH` (`brew install ffmpeg` / `sudo apt install ffmpeg` / `winget install Gyan.FFmpeg`)
- **API Key gratuita de Last.fm:** créala en [https://www.last.fm/api/account/create](https://www.last.fm/api/account/create)

---

## Instalación Global

### Opción 1 — Instalador del monorepo (recomendada)

**macOS / Linux:**
```bash
git clone https://github.com/portaldj/dj-skills.git
cd dj-skills
./install.sh --skill dj-metadata-enricher
```

**Windows (PowerShell):**
```powershell
git clone https://github.com/portaldj/dj-skills.git
cd dj-skills
.\install.ps1 -Skill dj-metadata-enricher
```

### Opción 2 — Con `npx skills`

```bash
npx skills add portaldj/dj-skills -s dj-metadata-enricher -g
```

---

## Configurar la API key de Last.fm (primera vez)

Puedes hacerlo **manualmente** antes de usar la skill, o dejar que el agente te la solicite al ejecutar `/dj-metadata-enricher`:

```bash
# Opción A — Guardado seguro interactivo en ~/.dj-skills/config.json (entrada oculta)
python3 <SKILL_DIR>/scripts/config_lastfm.py set --prompt

# Opción B — Variable de entorno en tu ~/.zshrc o ~/.bashrc
export LASTFM_API_KEY="tu_api_key_de_lastfm"
```

---

## Cómo usarla

Desde cualquier carpeta en tu agente de IA:

```text
/dj-metadata-enricher
```
*(El agente verificará tu API key de Last.fm y te pedirá la carpeta de tu librería)*

O pasando la ruta directamente:

```text
/dj-metadata-enricher ~/Music/Libreria_DJ_Organizada
/dj-metadata-enricher "/Volumes/USB DJ/Open Format"
```

---

## Deshacer cambios (Rollback 100% reversible)

```bash
python3 <SKILL_DIR>/scripts/apply_metadata_safe.py rollback \
  --backup "~/.dj-skills/backups/metadata/<run>" \
  --all   # o --filter "Artista"
```
