---
name: dj-metadata-enricher
description: Parte 2 del flujo DJ Open Format. Configura y valida la API key de Last.fm del usuario, analiza una librería musical de DJ y enriquece de forma segura únicamente carátula (JPEG baseline compatible con CDJs/Rekordbox/Serato), año y álbum — limpiando edits de DJ pools (Intro, Dirty, Short Edit, ReDrum) mientras detecta y preserva remixes oficiales lanzados en Single/EP/Álbum con su propia carátula, manteniendo 100% intactos Serato GEOB, BPM, Key, género y audio. Activar para completar o actualizar carátulas, años y álbumes de una librería DJ, o mediante /dj-metadata-enricher [ruta].
compatibility: Requires Python 3.9+, mutagen (pip install -r requirements.txt), ffmpeg in PATH, internet access for Last.fm API (and free MusicBrainz/iTunes complements), and a free Last.fm API key. Works on macOS, Linux, and Windows.
metadata:
  author: "Portal DJ"
  version: "1.0.0"
  repository: "https://github.com/portaldj/dj-skills"
---

# DJ Metadata Enricher (Parte 2 — Portal DJ)

Skill complementaria (**Parte 2**) de `dj-open-format-music-curator`. Tras haber curado y organizado una librería DJ (o sobre cualquier carpeta musical existente), consulta la **API de Last.fm** (con verificación complementaria gratuita en MusicBrainz / Cover Art Archive / iTunes cuando Last.fm omite año, entrega portada vacía/placeholder o devuelve un recopilatorio) para actualizar **exclusivamente**:

- **Carátula** (`APIC` / `covr` / `Picture` normalizada a **JPEG baseline máx. 600×600**, lista para **CDJ-2000NXS2, CDJ-3000, Rekordbox, Serato DJ Pro, VirtualDJ y Engine DJ**)
- **Año** (`TDRC` / `TYER` / `©day` / `date`)
- **Álbum** (`TALB` / `©alb` / `album`)

Preservando **100% intactos** `artist`, `title`, `genre`, `bpm`, `key`, `comment`, `TXXX`, `TSOP`, **todos los frames Serato `GEOB`** y el stream de audio bit-idéntico.

---

## 0. Flujo de Inicio Obligatorio (API Key de Last.fm + Carpeta de Librería)

Esta skill puede invocarse globalmente desde cualquier carpeta con `/dj-metadata-enricher` o `/dj-metadata-enricher <ruta>`.

### Paso 0.1 — Resolver `<SKILL_DIR>` y `<PYTHON>` (NUNCA usar `./skills/...`)
- `<SKILL_DIR>` es la ruta absoluta de la carpeta que contiene este `SKILL.md` (si el runtime no la expone, localizarla en `~/.gemini/config/skills/dj-metadata-enricher`, `~/.claude/skills/dj-metadata-enricher`, `~/.agents/skills/dj-metadata-enricher`, `~/.codex/skills/dj-metadata-enricher`, `~/.cursor/skills/dj-metadata-enricher` o `.agents/skills/dj-metadata-enricher`).
- `<PYTHON>` es `<SKILL_DIR>/.venv/bin/python` (macOS/Linux) o `<SKILL_DIR>/.venv/Scripts/python.exe` (Windows) si existe; de lo contrario `python3` / `python`.
- Scripts empaquetados:
  - [scripts/check_env.py](scripts/check_env.py) — preflight de dependencias, API key y rutas sugeridas
  - [scripts/config_lastfm.py](scripts/config_lastfm.py) — gestión segura de la API key de Last.fm (`~/.dj-skills/config.json`, permisos `0600`)
  - [scripts/resolve_metadata.py](scripts/resolve_metadata.py) — Fase 1 (solo lectura): análisis de variantes, búsqueda en 2 etapas y staging de carátulas
  - [scripts/apply_metadata_safe.py](scripts/apply_metadata_safe.py) — Fase 2: prueba piloto, respaldo lossless, escritura verificada, auditoría y rollback
  - [references/matching-and-variants.md](references/matching-and-variants.md) — catálogo completo de variantes, remixes oficiales vs bootlegs y reglas QA

### Paso 0.2 — Verificar o Configurar la API Key de Last.fm (Primera Vez)
Ejecutar el preflight inicial:

```bash
<PYTHON> "<SKILL_DIR>/scripts/check_env.py"
```

- **Si faltan `mutagen` o `ffmpeg`:** informar los comandos exactos de instalación devueltos por `check_env.py` y detenerse hasta resolverlo.
- **Si `Last.fm API key: NOT CONFIGURED`:**
  1. Explicar brevemente al usuario cómo obtener su API key gratuita en [https://www.last.fm/api/account/create](https://www.last.fm/api/account/create) (toma ~1 minuto; solo necesita el campo **API key**, no el Shared Secret).
  2. Ofrecerle las dos formas de configurarla:
     - **Opción A (asistida):** que la pegue en el chat y el agente la valida y guarda de forma segura en `~/.dj-skills/config.json` (`chmod 600`) mediante `config_lastfm.py set --from-stdin` (nunca en el repo ni en la carpeta de música ni en logs).
     - **Opción B (manual en su terminal):**
       ```bash
       <PYTHON> "<SKILL_DIR>/scripts/config_lastfm.py" set --prompt
       ```
       *(o exportar `LASTFM_API_KEY` en su shell).*
  3. **Nunca continuar a Fase 1 sin una API key configurada y verificada.**

### Paso 0.3 — Solicitar y Validar la Carpeta de la Librería (`<DIR_MUSICA>`)
- Si el usuario ya pasó `<ruta>` en `/dj-metadata-enricher <ruta>`, limpiar comillas externas, expandir `~` y validar la ruta.
- Si NO pasó ruta (invocó solo `/dj-metadata-enricher`), **preguntarle explícitamente la ruta de la carpeta de su librería musical** (y confirmar si desea también opciones especiales como incluir `_REVISION/` o cambiar el modo por defecto).
- Ejecutar el preflight con la ruta objetivo para obtener estadísticas, detección automática de estructura de Parte 1 y rutas sugeridas de trabajo/respaldo fuera de `<DIR_MUSICA>`:

```bash
<PYTHON> "<SKILL_DIR>/scripts/check_env.py" --target "<DIR_MUSICA>"
```

---

## 1. Principios y Variantes Cubiertas (Leer antes de resolver casos dudosos)

Consultar el detalle completo en [references/matching-and-variants.md](references/matching-and-variants.md). Reglas clave:

1. **Alcance físico estricto:** Nunca modificar archivos fuera de `<DIR_MUSICA>`, y nunca guardar caché, planes ni respaldos visibles dentro de `<DIR_MUSICA>` (`<DIR_TRABAJO>` en `~/.dj-skills/runs/metadata/...` y `<DIR_RESPALDO>` en `~/.dj-skills/backups/metadata/...`).
2. **Integración inteligente con Parte 1 (`dj-open-format-music-curator`):**
   - Omite `_REVISION/` por defecto (habilitable con `--include-revision`).
   - Omite automáticamente (`SKIP_NON_CATALOG`) pistas de `10_Transitions/`, `11_Mashups_y_Bootlegs/`, `12_DJ_Tools/03_Party_Breaks_y_Halloween` y cualquier archivo cuyo nombre indique transición BPM, mashup, party break u open show (no tienen álbum comercial único).
   - **Sí procesa** `12_DJ_Tools/01_Acapellas` y `02_Instrumentals` (limpiando `(Acapella)`/`(Instrumental)` para recuperar la metadata de la canción original, sin tocar `title`).
   - Omite `.wav` de forma segura (`UNSUPPORTED_FORMAT_WAV`) por la incompatibilidad de carátulas ID3 en WAV en CDJs.
3. **Limpieza inteligente del query `Artista - Título`:**
   - Elimina ruido de DJ pools (`Intro`, `Outro`, `Clean`, `Dirty`, `Short Edit`, `Quick Hit`, `Extended`, `Club Mix`, `Radio Edit`, `ReDrum`, `Slam`, `Hype`, `Acapella Intro/Out`, `DJ City`, `BPM Supreme`, `BPMLatino`, Camelot/BPM `3A 99`, `(1)`, `.mp3.mp3`).
   - **Preserva paréntesis que son parte real del título** (`I'm Good (Blue)`, `(It Goes Like) Nanana`, `(I Can't Get No) Satisfaction`, `Don't You (Forget About Me)`).
4. **Resolución en 2 Etapas — Remix Oficial vs. Bootleg / Edit de Pool DJ:**
   - **Etapa 1 (Official Remix Probe):** Si el track contiene una cláusula de remix potencialmente oficial (ej. `(Tiësto Remix)`, `(Cedric Gervais Remix)`, `(PNAU Remix)`, `(Remix)` con artistas invitados, `(Salsa Version)`, `(Acoustic)`), el motor busca **primero** si existe un **lanzamiento comercial oficial** (Single, EP o Álbum de Remixes) que coincida con ese remix y tenga álbum/año/carátula propios -> `OFFICIAL_REMIX`.
   - **Etapa 2 (Base Track Fallback):** Si el track es un bootleg/rework/edit de DJ pool (ej. `Olix DJ`, `DJ Danny`, `Alex VIP`, `Bootleg`, `ReWork`, `ReFix`, `Flip`) o Etapa 1 no encuentra ningún lanzamiento oficial verificado, busca limpiamente por `Artista - Título Base` y lo marca transparentemente como `BASE_TRACK_FALLBACK` (confianza `MEDIUM`) para revisión del DJ en el punto de control.
5. **Protecciones frente a trampas de Last.fm:**
   - Detecta y evita álbumes recopilatorios (`Greatest Hits`, `Now That's What I Call Music`, `Top 100`, `Summer Hits`, `Various Artists`), complementando año/álbum/carátula con MusicBrainz / Cover Art Archive / iTunes cuando Last.fm omite `releasedate` o devuelve portada placeholder (`2a96cbd8...`). *(Nunca usa `wiki.published` como año.)*
   - Deduplica consultas de hermanos (`Original`, `Intro`, `Short Edit`, `Quick Hit`) mediante caché persistente SQLite (`~/.dj-skills/cache/metadata_cache.sqlite`) respetando rate limits.
   - Banderas QA automáticas si hay conflicto de época con carpetas de Parte 1 (ej. `Old_School` con año `>= 2018`) o deriva de año `>= 4` años.

---

## 2. Flujo de Trabajo Obligatorio (2 Fases + Punto de Control)

### Fase 1 — Resolución Forense de Metadatos y Staging de Carátulas (Solo Lectura)

*(Este paso realiza consultas HTTPS a Last.fm y fuentes complementarias; no modifica ningún archivo dentro de `<DIR_MUSICA>`.)*

```bash
<PYTHON> "<SKILL_DIR>/scripts/resolve_metadata.py" \
  --target "<DIR_MUSICA>" \
  --out "<DIR_TRABAJO>"
```

Opciones útiles según lo que pida el usuario:
- `--max-cover-size 600` *(default: 600px JPEG baseline compatible con CDJ-2000NXS2/3000)*
- `--include-revision` *(si quiere procesar también `_REVISION/`)*
- `--skip-dj-tools` *(si prefiere omitir también Acapellas/Instrumentals)*
- `--lastfm-only` *(si exige consultar estrictamente solo Last.fm sin complementos gratuitos)*

---

### Punto de Control Obligatorio (DETENERSE Y ESPERAR APROBACIÓN)

Al finalizar la Fase 1:
- **DETENERSE INMEDIATAMENTE.** Prohibido escribir un solo tag o carátula sin autorización expresa del usuario.
- Presentar un informe claro que incluya:
  1. Resumen numérico: tracks escaneados, consultas únicas (ahorro por caché/deduplicación), `HIGH`, `MEDIUM`, `NO_MATCH`, `SKIP_NON_CATALOG` (transiciones/mashups/breaks), `_REVISION/` omitidos, `.wav` omitidos, tracks con Serato `GEOB` detectados.
  2. Desglose por tipo de emparejamiento con ejemplos reales:
     - `EXACT_ORIGINAL` (tracks originales limpios)
     - `OFFICIAL_REMIX` (remixes oficiales con su propio Single/EP/Álbum y carátula)
     - `BASE_TRACK_FALLBACK` (bootlegs/remixes no oficiales resueltos al tema original)
  3. Lista explícita de **casos con banderas QA** (`ERA_MISMATCH`, `YEAR_DRIFT`, `POSSIBLE_COMPILATION_ALBUM`, `NO_MATCH`) y casos `MEDIUM`.
  4. Enlaces/rutas a `<DIR_TRABAJO>/enrichment_plan.json` y `<DIR_TRABAJO>/enrichment_plan.csv`.
  5. Confirmar con el usuario antes de ejecutar Fase 2:
     - **Modo de escritura (`--mode`):**
       - `smart` *(recomendado)*: completa faltantes y reemplaza álbumes basura de DJ pools (`BPM Supreme`, `DJcity`, etc.), respetando álbumes/años válidos existentes.
       - `fill-missing`: solo rellena campos vacíos.
       - `overwrite`: sobreescribe los campos seleccionados con los datos oficiales verificados.
     - **Campos (`--fields`):** `cover,year,album` *(por defecto los 3)*.
     - **Umbral de confianza (`--min-confidence`):** `HIGH` *(recomendado)* o `MEDIUM` *(incluye `BASE_TRACK_FALLBACK` y casos revisados)*.

---

### Fase 2 — Escritura Segura de Carátula, Año y Álbum (Solo tras Aprobación Expresa)

Toda la Fase 2 corre **100% local y offline** usando las carátulas ya normalizadas en `<DIR_TRABAJO>/covers_staged/`.

```bash
# 1. Prueba piloto aislada sobre copias temporales (MP3 ID3v2.2/v2.3/v2.4/sin-tags, M4A, FLAC, AIFF)
#    Verifica: audio MD5 intacto, 0 diffs en tags no-objetivo (Serato GEOB/TSOP/BPM/Key/Genre) y rollback 100%
<PYTHON> "<SKILL_DIR>/scripts/apply_metadata_safe.py" pilot \
  --target "<DIR_MUSICA>" \
  --plan "<DIR_TRABAJO>/enrichment_plan.json" \
  --mode "<MODE>" \
  --fields "<FIELDS>" \
  --min-confidence "<MIN_CONF>"

# 2. Ejecución masiva (EXIGE --confirm-user-approved) con respaldo lossless fuera de <DIR_MUSICA>
<PYTHON> "<SKILL_DIR>/scripts/apply_metadata_safe.py" execute \
  --target "<DIR_MUSICA>" \
  --plan "<DIR_TRABAJO>/enrichment_plan.json" \
  --backup "<DIR_RESPALDO>" \
  --mode "<MODE>" \
  --fields "<FIELDS>" \
  --min-confidence "<MIN_CONF>" \
  --confirm-user-approved

# 3. Auditoría final independiente en disco (cobertura de carátula/año/álbum + recuento Serato GEOB intacto)
<PYTHON> "<SKILL_DIR>/scripts/apply_metadata_safe.py" verify \
  --target "<DIR_MUSICA>"
```

Para deshacer por completo (o filtrado por artista/ruta) y restaurar exactamente las carátulas, años y álbumes originales:

```bash
<PYTHON> "<SKILL_DIR>/scripts/apply_metadata_safe.py" rollback \
  --backup "<DIR_RESPALDO>" \
  --all   # o --filter "Artista"
```
