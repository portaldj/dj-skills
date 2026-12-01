---
name: dj-open-format-music-curator
description: Curaduría musical Open Format, auditoría forense de audio/metadatos, organización no destructiva en la taxonomía DJ aprobada (12 categorías), prioridad Dirty sobre Clean, detección de duplicados por MD5/envolvente PCM y eliminación segura de carátulas incrustadas (preservando ID3/MP4, Serato GEOB y audio intacto). Activar al organizar, auditar, depurar o preparar carpetas musicales para DJs, o mediante el comando /dj-open-format-music-curator <ruta>.
compatibility: Requires Python 3.9+, mutagen (pip install -r requirements.txt), and ffmpeg in PATH. Works on macOS, Linux, and Windows.
metadata:
  author: "Portal DJ"
  version: "2.0.0"
  repository: "https://github.com/portaldj/dj-skills"
---

# DJ Open Format Music Curator

Skill global especializada en transformar carpetas de música desorganizadas (packs de pools DJ, descargas mensuales, USBs de cabina o colecciones heredadas) en una librería profesional **Open Format** lista para cabina (**Rekordbox, Serato DJ Pro, VirtualDJ, Engine DJ**), aplicando una metodología determinista, taxonomía estandarizada y controles estrictos de seguridad y trazabilidad.

---

## 0. Invocación Global (`/dj-open-format-music-curator <ruta>`) y Resolución de Rutas

Esta skill está diseñada para instalarse **globalmente** y ejecutarse desde cualquier workspace o carpeta del equipo invocando:

```text
/dj-open-format-music-curator <ruta-a-carpeta-de-musica>
```

Antes de ejecutar cualquier fase, resolver estos cuatro valores de forma obligatoria:

1. **Carpeta objetivo (`<DIR_MUSICA>`):**
   - Tomar el argumento `<ruta>` recibido tras `/dj-open-format-music-curator` (eliminando comillas externas si las hay, expandiendo `~` o variables de entorno y resolviendo rutas relativas al directorio actual).
   - Si el usuario invocó `/dj-open-format-music-curator` **sin indicar ruta**, pedirle primero la ruta exacta de la carpeta de música y **no ejecutar nada** hasta recibirla.
2. **Directorio de la skill (`<SKILL_DIR>`):**
   - `<SKILL_DIR>` es la ruta absoluta del directorio que contiene este archivo `SKILL.md` (conocida al cargar la skill). **Nunca asumir `./skills/dj-open-format-music-curator/` en el directorio de trabajo actual.**
   - Si el runtime no expone la ruta al cargar `SKILL.md`, localizarla comprobando en orden:
     `~/.gemini/config/skills/dj-open-format-music-curator`, `~/.claude/skills/dj-open-format-music-curator`, `~/.agents/skills/dj-open-format-music-curator`, `~/.codex/skills/dj-open-format-music-curator`, `~/.cursor/skills/dj-open-format-music-curator` o `.agents/skills/dj-open-format-music-curator` en el workspace actual.
   - Scripts empaquetados (rutas relativas a `<SKILL_DIR>`):
     - [scripts/check_env.py](scripts/check_env.py) — preflight de entorno y rutas sugeridas (solo stdlib)
     - [scripts/audit_library.py](scripts/audit_library.py) — Fase 1A auditoría forense solo lectura
     - [scripts/organize_library.py](scripts/organize_library.py) — Fase 1B validación, QA, movimiento no destructivo y rollback
     - [scripts/strip_covers_safe.py](scripts/strip_covers_safe.py) — Fase 2 piloto, limpieza segura de carátulas, verificación y restauración
     - [references/approved-taxonomy.md](references/approved-taxonomy.md) — taxonomía completa y criterios detallados
3. **Intérprete Python (`<PYTHON>`) y Preflight Obligatorio:**
   - Si existe `<SKILL_DIR>/.venv/bin/python` (macOS/Linux) o `<SKILL_DIR>/.venv/Scripts/python.exe` (Windows), usarlo como `<PYTHON>`; en caso contrario usar `python3` (macOS/Linux) o `python` (Windows). *(Además, los scripts detectan y usan `<SKILL_DIR>/.venv` automáticamente si `mutagen` no está en el Python del sistema.)*
   - Ejecutar el preflight **antes de Fase 1A**:
     ```bash
     <PYTHON> "<SKILL_DIR>/scripts/check_env.py" --target "<DIR_MUSICA>"
     ```
   - Si `check_env.py` reporta `NOT READY` (falta `mutagen`, falta `ffmpeg` o la ruta no existe/no es legible), mostrar al usuario exactamente lo que falta con los comandos de instalación indicados y **detenerse** hasta resolverlo (o pedir permiso para crear `<SKILL_DIR>/.venv` e instalar `requirements.txt`).
4. **Rutas de trabajo (`<DIR_TRABAJO>`) y respaldo (`<DIR_RESPALDO>`):**
   - **Nunca guardar reportes, planes ni respaldos visibles dentro de `<DIR_MUSICA>`** (los scripts rechazan carpetas no ocultas dentro de `--target` para no contaminar Rekordbox/Serato ni las cuentas de verificación).
   - Usar por defecto las rutas aisladas y persistentes sugeridas por `check_env.py`:
     - `<DIR_TRABAJO>`: `~/.dj-open-format-curator/runs/<carpeta>_<YYYYMMDD_HHMMSS>`
     - `<DIR_RESPALDO>` (solo Fase 2 tras aprobación): `~/.dj-open-format-curator/backups/<carpeta>_<YYYYMMDD_HHMMSS>/cover_backup`
   - Si el sandbox activo restringe escritura fuera del workspace del usuario, usar el directorio `scratch` de la sesión para `<DIR_TRABAJO>` y acordar con el usuario una ruta persistente fuera de `<DIR_MUSICA>` para `<DIR_RESPALDO>` en el Punto de Control (nunca usar `/tmp` para respaldos de carátulas ni manifiestos de rollback).

---

## 1. Principios Innegociables y Gobernanza

1. **Alcance físico estricto:** Operar sobre archivos de audio **exclusivamente** dentro de `<DIR_MUSICA>`. Nunca mover, modificar ni eliminar archivos fuera de esa ruta.
2. **Bloqueo de metodología y taxonomía aprobada:** Utilizar **únicamente** la estructura de 12 categorías + `_REVISION` definida en [references/approved-taxonomy.md](references/approved-taxonomy.md). **Prohibido inventar nuevas categorías, renombrar carpetas aprobadas o cambiar reglas de selección sin consultar y obtener aprobación expresa del usuario.** Si una colección incluye géneros ausentes en la taxonomía aprobada, ubicarlos temporalmente en `_REVISION/03_Pendientes_Identificacion` y proponer la incorporación en el punto de control (pudiendo aprobarlas luego con `--custom-approved-folders`).
3. **Calidad antes que velocidad:** Nunca clasificar automáticamente confiando solo en el nombre del archivo o en un tag genérico (`Latin`, `Dance`, `Urban`, `Other`). Combinar metadatos reales, contexto de pool DJ e investigación web.
4. **Prioridad Dirty sobre Clean:** Conservar siempre la versión **Dirty** cuando exista una versión **Clean** de la **misma edición exacta**. Conservar ambas si aportan utilidades DJ diferentes (ej. Radio vs Extended, o pools distintos).
5. **Conservar antes que eliminar:** Ante cualquier duda sobre identidad musical, duplicación o equivalencia Clean/Dirty, conservar el archivo y marcarlo para revisión.
6. **Cero carpetas vacías:** Crear únicamente las carpetas de la taxonomía aprobada que reciban al menos 1 track real en la colección trabajada.
7. **Trazabilidad total y autorización obligatoria:** Ninguna operación destructiva, modificación de metadatos o eliminación de carátulas se ejecuta sin autorización expresa del usuario tras revisar el informe de Fase 1.

---

## 2. Flujo de Trabajo Obligatorio (3 Fases con Punto de Control)

### Fase 1A — Auditoría Forense e Investigación Musical (Solo Lectura)

Antes de mover un solo archivo, ejecutar el inventario completo en modo solo lectura:

```bash
<PYTHON> "<SKILL_DIR>/scripts/audit_library.py" \
  --target "<DIR_MUSICA>" \
  --out "<DIR_TRABAJO>/audit"
```

Este paso extrae automáticamente:
- Inventario completo (`inventory_raw.json`) de todos los formatos de audio (`.mp3`, `.m4a`, `.mp4`, `.flac`, `.wav`, `.aif`, `.aiff`, `.ogg`, `.opus`, `.aac`, `.wma`), omitiendo de forma segura directorios ocultos/de sistema (`.Spotlight-V100`, `.Trashes`, `__MACOSX`, `$RECYCLE.BIN`, `System Volume Information`), y detectando metadatos incompletos (género, BPM, año, artista/título), carátulas incrustadas, versión ID3 y presencia de frames **Serato `GEOB`** (beatgrids/cues).
- Escaneo paralelo **MD5 del stream de audio comprimido** (`ffmpeg -map 0:a:0 -c:a copy -f md5 -`) en toda la librería para detectar duplicados 100% bit-idénticos aunque tengan nombres, pools o tags diferentes (`audit_forensics.json`).
- Emparejamiento automático de candidatos **Clean vs Dirty** (exactos y fuzzy por erratas de pools) y verificación de **envolvente PCM en 3 ventanas (inicio 0–15 s, centro y cierre últimos 15 s)** para distinguir duplicados re-codificados reales (`MAE <= 0.02` en las tres ventanas) de ediciones con distinto intro/outro.

**Investigación musical obligatoria (nunca inventar):**
- Consultar fuentes web (Discogs, Beatport, Spotify, Apple Music, Genius, pools DJ) para todo track sin género, con género genérico (`Latin`, `Other`, `Club`, `00s`), con artistas desconocidos o remixes ambiguos.
- Determinar para cada track: artista, título, género/subgénero real **en pista**, tipo de versión (`Original`, `Remix`, `Extended`, `Intro`, `Outro`, `Short Edit`, `Quick Hit`, `Bootleg`, `Mashup`, `Transition`, `Acapella`, `Instrumental`), estado vocal (`Dirty`, `Clean`, `Unmarked`) y época (clave para separar `Reggaeton Actual` vs `Old School`, y `Hip Hop Actual` vs `Throwbacks`).
- Todo track cuya clasificación no pueda confirmarse con seguridad va a `_REVISION/03_Pendientes_Identificacion`.

---

### Fase 1B — Clasificación Open Format, QA y Organización Física No Destructiva

Aplicar estrictamente el orden de precedencia y criterios documentados en [references/approved-taxonomy.md](references/approved-taxonomy.md):

1. **Cuarentena segura de duplicados confirmados (`_REVISION/02_Duplicados_Detectados`):**
   - Agrupar por componentes conectados de duplicados confirmados (MD5 de audio idéntico o envolvente inicio/centro/fin `MAE <= 0.02`).
   - Conservar siempre la mejor copia según jerarquía de calidad: mayor bitrate (ej. 320 kbps > 128 kbps) > nombre limpio sin sufijos `(1)`, `.mp3.mp3` ni erratas > metadatos más completos (género, BPM, año, comentarios).
   - **Excepción crítica:** Si dos archivos con mismo MD5 son un par `Clean` + `Dirty`, resolverlo bajo la regla Clean/Dirty (`_REVISION/01_Clean_Apartadas`), no como duplicado genérico.
2. **Prioridad Dirty sobre Clean (`_REVISION/01_Clean_Apartadas`):**
   - Apartar el archivo `Clean` **únicamente** cuando exista un `Dirty` de la **misma edición exacta** (mismo tipo de edit/remix/pool y diferencia de duración `<= 5.0 s`, o verificado por envolvente si hay errata tipográfica en el nombre del pool).
   - **Conservar ambos** si difieren en estructura/duración (`> 5 s`), si son edits distintos (ej. `Radio Edit Clean` vs `Extended Mix` sin etiqueta de DJcity, `Intro` vs `Short Edit`, o intros de pools diferentes) y documentar los casos fronterizos para el usuario.
   - Si solo existe versión `Clean`, conservarla en su carpeta musical.
3. **Jerarquía de clasificación en pista (regla Remix-Genre-First):**
   - **Nivel 1 — Estacional Navidad / Año Nuevo:** Todo track navideño, villancico o Christmas Edit va a `09_Navidad_y_Holiday/` (subdividido en Tropical/Cumbia, Urbano/Club o Pop/Regional/Clásicos).
   - **Nivel 2 — Herramientas de mezcla especializadas:**
     - `10_Transitions/`: Cambios reales de BPM (`01_Subida_Up_BPM`, `02_Bajada_Down_BPM`) y cruces/wordplays (`03_Segues_y_Wordplays`).
     - `12_DJ_Tools/`: **Solo** acapellas puras standalone (`01_Acapellas`), instrumentales puros (`02_Instrumentals`) y Party Breaks / Halloween Open Shows (`03_Party_Breaks_y_Halloween`). *Nunca enviar `Acapella Intro`, `Acapella Starter` ni `Acapella Break` aquí: son canciones completas y permanecen en su género.*
     - `11_Mashups_y_Bootlegs/`: Solo cruces multi-canción reales (`01_Mashups_Latinos`, `02_Mashups_Anglo_y_Club`). Un remix/bootleg de **una sola canción** va en la carpeta del género del remix.
   - **Nivel 3 — Género reproducible del Remix/Edit (no del artista original):**
     - Ej.: Afro House remix de una Bachata -> `04_Electronica_y_Dance/02_Afro_House`; Salsa remix de Pop Anglo -> `02_Tropical_y_Caribe_Latino/01_Salsa`; Dembow remix de Reggaetón/Pop -> `01_Urbano_Latino/04_Dembow`.
   - **Nivel 4 — Incertidumbre:** Si no se puede verificar con certeza -> `_REVISION/03_Pendientes_Identificacion`.

**Formato requerido para `<DIR_TRABAJO>/classification_plan.json`:**

```json
{
  "tracks": [
    {
      "id": 1,
      "src_rel": "subcarpeta/Artista - Cancion (Dirty).mp3",
      "filename": "Artista - Cancion (Dirty).mp3",
      "dest_folder": "01_Urbano_Latino/01_Reggaeton_Actual",
      "status": "ORGANIZED",
      "cd_status": "DIRTY",
      "raw_genre": "Reggaeton",
      "bpm": 96,
      "year": "2025",
      "duration": 210.5,
      "bitrate": 320000,
      "reason": "Reggaeton comercial contemporaneo"
    }
  ]
}
```
*(Si dos archivos originarios de distintas subcarpetas comparten exactamente el mismo nombre y terminan en la misma carpeta destino —p. ej. duplicados en `_REVISION/02_Duplicados_Detectados`—, añadir el campo opcional `"dest_filename"` solo en el archivo colisionado para evitar conflictos sin perder el original.)*

**Validación, QA y ejecución no destructiva:**

```bash
# 1. Validar que el plan respeta 100% la taxonomía aprobada y límites de ruta
<PYTHON> "<SKILL_DIR>/scripts/organize_library.py" validate \
  --target "<DIR_MUSICA>" \
  --plan "<DIR_TRABAJO>/classification_plan.json"

# 2. Ejecutar auditoría QA (anomalías de BPM, hermanos divididos, fugas de acapellas/clean)
<PYTHON> "<SKILL_DIR>/scripts/organize_library.py" qa \
  --plan "<DIR_TRABAJO>/classification_plan.json"

# 3. Mover archivos físicamente SIN eliminar nada ni tocar ID3/carátulas (genera manifiesto JSON + CSV)
<PYTHON> "<SKILL_DIR>/scripts/organize_library.py" execute \
  --target "<DIR_MUSICA>" \
  --plan "<DIR_TRABAJO>/classification_plan.json" \
  --manifest-dir "<DIR_TRABAJO>"
```

*(Para deshacer por completo una organización, usar `<PYTHON> "<SKILL_DIR>/scripts/organize_library.py" rollback --target "<DIR_MUSICA>" --manifest "<DIR_TRABAJO>/phase1_move_manifest.json"`.)*

---

### Punto de Control Obligatorio (DETENERSE Y ESPERAR APROBACIÓN)

Al finalizar la Fase 1B:
- **DETENERSE INMEDIATAMENTE.** Prohibido modificar etiquetas/carátulas o eliminar archivos automáticamente.
- Presentar al usuario un informe completo que incluya:
  1. Conteos exactos (archivos originales, organizados, Dirty conservadas, Clean conservadas, Clean apartadas, duplicados confirmados, pendientes, archivos con metadatos incompletos, 0 eliminaciones).
  2. Estructura final de carpetas creada (sin carpetas vacías).
  3. Resumen musical con ejemplos reales por cada categoría y subcarpeta.
  4. Informe detallado Clean vs Dirty (incluyendo pares fuzzy y pares conservados por distinta utilidad).
  5. Lista explícita de **todos los casos dudosos** que requieren decisión del usuario.
  6. Rutas/enlaces a los manifiestos de trazabilidad (`phase1_move_manifest.json` y `phase1_move_manifest.csv`) y preguntar expresamente si aprueba pasar a **Fase 2 (eliminación segura de carátulas con respaldo restaurable)** o desea ajustes primero.
- Si el usuario solicita ajustes en categorías, nombres o casos dudosos, aplicarlos y re-verificar antes de continuar.

---

### Fase 2 — Eliminación Segura de Carátulas Incrustadas (Solo tras Aprobación Expresa)

Reglas técnicas estrictas verificadas en producción:
- Eliminar **únicamente** portadas incrustadas (`APIC` en MP3, `covr` en M4A/MP4, `pictures` en FLAC).
- Preservar **100% intactos** artista, título, álbum, género, año, BPM, tonalidad, comentarios, `TXXX`, `TSOP` y **todos los frames Serato `GEOB`**.
- **Nunca llamar a `update_to_v23()` en `mutagen`** (elimina silenciosamente frames como `TSOP` en archivos `ID3v2.2`). Guardar `ID3v2.3` con `v2_version=3` y `ID3v2.2`/`ID3v2.4` con `v2_version=4`, usando `padding=lambda info: 1024` para recuperar el espacio real en disco manteniendo margen rápido para software DJ.
- Cero recomprensión ni alteración del audio. Verificar integridad con MD5 de stream (`ffmpeg -c:a copy -f md5`) y, para MP3s con tags finales heredados (`ID3v1`/`APEv2`), verificación automática por PCM decodificado (`-c:a pcm_s16le -f md5`) + sync header MP3.
- Respaldo previo obligatorio en bóveda deduplicada por SHA256 (`blobs/` + `cover_backup_manifest.json`) fuera de `<DIR_MUSICA>`, con escritura thread-safe (`pid + thread_ident`) que permite restauración 100% lossless en cualquier momento.

**Procedimiento obligatorio en 3 comandos:**

```bash
# 1. Prueba piloto aislada sobre copias temporales (ID3v2.2, v2.3, v2.4, M4A, FLAC) SIN tocar originales
<PYTHON> "<SKILL_DIR>/scripts/strip_covers_safe.py" pilot \
  --target "<DIR_MUSICA>"

# 2. Ejecución masiva (exige --confirm-user-approved) con respaldo lossless y verificación 100%
<PYTHON> "<SKILL_DIR>/scripts/strip_covers_safe.py" execute \
  --target "<DIR_MUSICA>" \
  --backup "<DIR_RESPALDO>" \
  --confirm-user-approved

# 3. Auditoría final independiente en disco (0 carátulas restantes + recuento Serato GEOB intacto)
<PYTHON> "<SKILL_DIR>/scripts/strip_covers_safe.py" verify \
  --target "<DIR_MUSICA>"
```

Para restaurar carátulas (todas o filtradas por texto) desde el respaldo:

```bash
<PYTHON> "<SKILL_DIR>/scripts/strip_covers_safe.py" restore \
  --backup "<DIR_RESPALDO>" \
  --all   # o --filter "Artista"
```

---

## 3. Mapa Resumido de la Estructura Aprobada

Máximo 2 niveles de profundidad (detalle completo de las 43 subcarpetas y criterios exactos en [references/approved-taxonomy.md](references/approved-taxonomy.md)):

| Código | Categoría Principal | Subcarpetas Aprobadas |
| --- | --- | --- |
| `01` | `01_Urbano_Latino` | `01_Reggaeton_Actual`, `02_Reggaeton_Old_School`, `03_Latin_Trap`, `04_Dembow`, `05_Reparto_y_RKT` |
| `02` | `02_Tropical_y_Caribe_Latino` | `01_Salsa`, `02_Bachata`, `03_Merengue`, `04_Mambo_y_Merengue_Urbano`, `05_Cumbia`, `06_Punta_y_Folclore` |
| `03` | `03_Regional_Mexicano` | *(nivel directo: Corridos, Banda, Norteño, Quebradita, 3Ball)* |
| `04` | `04_Electronica_y_Dance` | `01_House_y_Tech_House`, `02_Afro_House`, `03_Latin_House_y_Tribal`, `04_Guaracha_y_Latin_Club`, `05_EDM_Dance_y_Club_Remixes`, `06_Moombahton` |
| `05` | `05_Hip_Hop_y_RnB` | `01_Hip_Hop_Actual`, `02_Hip_Hop_y_RnB_Throwbacks`, `03_RnB_Actual`, `04_UK_Rap_y_Drill` |
| `06` | `06_Afrobeats_Reggae_y_Caribe` | `01_Afrobeats_y_Amapiano`, `02_Dancehall_y_Basshall`, `03_Reggae_Classics`, `04_Soca` |
| `07` | `07_Pop_Rock_y_Classics` | `01_Latin_Pop`, `02_Pop_Anglo_y_Classics`, `03_Rock_en_Espanol` |
| `08` | `08_Internacional_y_World` | `01_Desi_Bollywood_y_Punjabi`, `02_Deutschrap_y_Euro_Urban`, `03_J_Hip_Hop` |
| `09` | `09_Navidad_y_Holiday` | `01_Tropical_y_Cumbia_Navidena`, `02_Urbano_y_Club_Christmas_Edits`, `03_Pop_Regional_y_Clasicos_Navidad` |
| `10` | `10_Transitions` | `01_Subida_Up_BPM`, `02_Bajada_Down_BPM`, `03_Segues_y_Wordplays` |
| `11` | `11_Mashups_y_Bootlegs` | `01_Mashups_Latinos`, `02_Mashups_Anglo_y_Club` |
| `12` | `12_DJ_Tools` | `01_Acapellas`, `02_Instrumentals`, `03_Party_Breaks_y_Halloween` |
| `_REV` | `_REVISION` | `01_Clean_Apartadas`, `02_Duplicados_Detectados`, `03_Pendientes_Identificacion` |

## 4. Requisitos y Compatibilidad Multiplataforma

- **Python 3.9+** con `mutagen>=1.47.0` (en el Python del sistema o aislado en `<SKILL_DIR>/.venv` vía `requirements.txt`).
- **FFmpeg** disponible en `PATH` o rutas estándar del sistema (`brew install ffmpeg` en macOS, `apt`/`dnf install ffmpeg` en Linux, `winget install Gyan.FFmpeg` en Windows).
- Todo el procesamiento de audio, metadatos y organización corre **100% local y offline**; solo la investigación musical de tracks sin género/ambiguos usa búsqueda web.
