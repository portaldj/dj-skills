# Variantes, Reglas de Emparejamiento y Seguridad — DJ Metadata Enricher

Esta referencia documenta todas las variantes contempladas para enriquecer **carátula**, **año** y **álbum** en librerías DJ reales sin corromper metadatos de cabina ni asignar portadas erróneas.

---

## 1. Configuración y Seguridad de la API Key de Last.fm

1. **Prioridad de lectura de la clave:**
   1. Argumento explícito `--api-key` (solo para pruebas puntuales; evitar exponerla en historial de shell).
   2. Variable de entorno `LASTFM_API_KEY` (ideal para configuración manual en `.zshrc`, `.bashrc` o entorno de Windows).
   3. Archivo seguro persistente `~/.dj-skills/config.json` (con permisos `0600` en macOS/Linux; ruta modificable mediante `DJ_SKILLS_CONFIG_DIR`).
2. **Validación en vivo:** Al guardar o verificar una clave, se prueba contra `ws.audioscrobbler.com/2.0/?method=chart.gettoptracks&limit=1` detectando:
   - **Error 10:** API key inválida.
   - **Error 26:** API key suspendida.
   - **Error 29 / HTTP 429:** Rate limit excedido (backoff exponencial automático).
3. **Regla de secreto:** Nunca guardar ni imprimir la API key completa en el repositorio, en la carpeta de música ni en `enrichment_plan.json` / logs.

---

## 2. Integración con Parte 1 (`dj-open-format-music-curator`) y Tipos de Carpetas

| Carpeta / Tipo de Archivo | Comportamiento por Defecto | Motivo |
| --- | --- | --- |
| `01_Urbano_Latino/` .. `09_Navidad_y_Holiday/` (o carpetas musicales normales) | **Procesar** | Canciones y remixes comerciales con lanzamiento oficial o track base identificable. |
| `12_DJ_Tools/01_Acapellas` y `02_Instrumentals` | **Procesar** (quitando `(Acapella)` / `(Instrumental)` del query) | Pertenecen a canciones oficiales reales; se recupera el álbum, año y carátula del tema original sin alterar `title`. |
| `10_Transitions/` | **Omitir (`SKIP_NON_CATALOG`)** | Transiciones BPM / Wordplays de DJ pools no tienen álbum ni carátula comercial única. |
| `11_Mashups_y_Bootlegs/` | **Omitir (`SKIP_NON_CATALOG`)** | Cruces multi-canción no oficiales (`Song A vs Song B`); asignar un álbum único sería incorrecto. |
| `12_DJ_Tools/03_Party_Breaks_y_Halloween/` | **Omitir (`SKIP_NON_CATALOG`)** | Open shows, scratches y party breaks de pools DJ sin edición comercial. |
| `_REVISION/` (`01_Clean_Apartadas`, `02_Duplicados_Detectados`, `03_Pendientes_Identificacion`) | **Omitir por defecto** (habilitable con `--include-revision`) | Cuarentena de Parte 1; evita gastar cuota de API en duplicados o tracks no identificados. |
| Archivos `.wav` | **Omitir (`UNSUPPORTED_FORMAT_WAV`)** | El soporte de carátulas incrustadas en chunks ID3 de WAV es inconsistente entre Rekordbox, Serato y CDJs. |
| Carpetas ocultas / sistema (`.Spotlight-V100`, `.Trashes`, `__MACOSX`, `$RECYCLE.BIN`, `System Volume Information`) | **Ignorar siempre** | Artefactos del sistema operativo o USBs. |

*(En librerías que NO pasaron por Parte 1, el detector por patrones de nombre también identifica y marca como `SKIP_NON_CATALOG` las transiciones `95-128`, mashups `vs / x Mashup`, party breaks, open shows, megamixes y sets en vivo.)*

---

## 3. Taxonomía de Variantes en Nombres de Archivos DJ

### 3A. Ruido de DJ Pools (SIEMPRE se limpia del query de búsqueda)
- **Edits estructurales de cabina:** `(Intro)`, `(Outro)`, `(Intro - Clean)`, `(Intro - Dirty)`, `(Clean)`, `(Dirty)`, `(Super Clean)`, `(Explicit)`, `(Short Edit)`, `(Quick Hit)`, `(QH)`, `(Extended)`, `(Extended Mix)`, `(Club Mix)`, `(Original Mix)`, `(Radio Edit)`, `(Main)`, `(Slam)`, `(Slam Intro)`, `(Hype)`, `(Hype Intro)`, `(ReDrum)`, `(Break)`, `(Breakdown)`, `(Acapella Intro)`, `(Acapella In/Out)`, `(Acapella Starter)`, `(Acapella Break)`, `(Hook First)`, `(Steady Tempo)`, `(Direct)`, `(Acapella)`, `(Acap)`, `(Instrumental)`, `(Inst)`, `(Percapella)`.
- **Etiquetas de pools / región / sufijos técnicos:** `(DJ City ...)`, `(BPM Supreme ...)`, `(BPMLatino ...)`, `(DMS ...)`, `(Club Killers ...)`, `(Heavy Hits ...)`, `(Promo Only ...)`, `(Latino)`, `(Europa, Latino)`, sufijos Camelot + BPM (`3A 99`, `12A 128`, `128 BPM`), duplicados `(1)`, `(2)`, dobles extensiones `.mp3.mp3`.

### 3B. Paréntesis que SÍ son parte real del título (PROHIBIDO borrarlos)
Nunca borrar paréntesis a ciegas; conservar subtítulos reales de canciones:
- `David Guetta & Bebe Rexha - I'm Good (Blue) (Clean).mp3` -> query limpio: `David Guetta & Bebe Rexha` — `I'm Good (Blue)`
- `Peggy Gou - (It Goes Like) Nanana (Extended).mp3` -> query limpio: `Peggy Gou` — `(It Goes Like) Nanana`
- `The Rolling Stones - (I Can't Get No) Satisfaction (Intro).mp3` -> conserva `(I Can't Get No)`
- `Simple Minds - Don't You (Forget About Me) (Short Edit).mp3` -> conserva `(Forget About Me)`
- `Part 2` / `Pt. 2` / `Vol. 52` -> se conservan siempre.

### 3C. Remixes Oficiales vs. Bootlegs / Remixes No Oficiales de DJ Pools (Resolución en 2 Etapas)

| Tipo de Remix | Ejemplos Reales | Estrategia de Resolución |
| --- | --- | --- |
| **Remix Oficial en Single / EP / Remix Album** | `Karol G - Provenza (Tiësto Remix)`, `Lana Del Rey - Summertime Sadness (Cedric Gervais Remix)`, `Elton John & Dua Lipa - Cold Heart (PNAU Remix)`, `Sech, Daddy Yankee... - Relación (Remix)`, `Luis Fonsi & Daddy Yankee - Despacito (Remix) [feat. Justin Bieber]`, `Dua Lipa - Don't Start Now (Dom Dolla Remix)` | **Etapa 1 (Official Remix Probe):** Buscar primero `Artista - Título (Remixer Remix)` (ya sin ruido `Intro`/`Dirty`/`Short Edit`). Verificar que el resultado oficial contenga explícitamente el calificador del remix/remixer, pertenezca a un Single/EP/Álbum comercial real (no compilación genérica) y tenga carátula/año propios -> **`OFFICIAL_REMIX`**. |
| **Bootleg / ReWork / ReFix / Edit de DJ Pool** | `Aventura - Obsesión (Olix DJ Afro House Remix)`, `Bad Bunny - Dakiti (DJ Danny Mambo Edit)`, `Dua Lipa - Levitating (Moombahton ReWork)`, `Track (Club Bootleg)`, `Track (Private Flip)` | Reconocido como remix/edit no oficial (palabras `Bootleg`, `ReWork`, `ReFix`, `Flip`, `Private Edit`, o editores conocidos de DJ pools). Salta directo a **Etapa 2 (Base Track Fallback)** -> obtiene álbum, año y carátula de la canción original y se etiqueta **`BASE_TRACK_FALLBACK`** para transparencia total en el Punto de Control. |
| **Remix candidato SIN lanzamiento oficial encontrado** | Un remix cuyo autor no está en la lista de pools, pero Etapa 1 no halla ningún Single/EP/Álbum oficial verificado | Cae automáticamente a **Etapa 2 (Base Track Fallback)** usando `Artista - Título Base` limpio -> se etiqueta **`BASE_TRACK_FALLBACK`** (confianza `MEDIUM` para visibilidad del DJ en el checkpoint). |

### 3D. Colaboraciones, Productores y Tags Incompletos o Sucios
- **Colaboraciones (`feat.`, `ft.`, `&`, `,`, `x`):** Cascada de consultas:
  1. `(artista_principal, título_limpio)`
  2. `(artistas_completos, título_limpio)`
  3. `(artista_secundario, título_limpio)` — crucial cuando el primer artista es productor (`Bizarrap & Quevedo`, `Tainy & Bad Bunny`, `Calvin Harris & Dua Lipa`, `DJ Khaled ft. Drake`).
- **Tags vacíos, genéricos o invertidos:** Si `TPE1` dice `Unknown`, `Various`, nombre de pool o está vacío, o `TIT2` repite `Artista - Título`, se cruza con el nombre de archivo normalizando homoglifos cirílicos y guiones tipográficos (`–`, `—`).
- **Hermanos de la misma canción:** Si hay 5 edits de la misma canción (`Original`, `Intro`, `Short Edit`, `Quick Hit`, `Acapella`), se deduplica el query en caché SQLite (`~/.dj-skills/cache/metadata_cache.sqlite`) y se hace **una sola consulta** a la API.

---

## 4. Defensas Específicas ante Limitaciones de Last.fm

1. **Álbumes recopilatorios basura:** Last.fm frecuentemente vincula canciones antiguas a compilaciones (`Now That's What I Call Music`, `Greatest Hits`, `Best Of`, `Top 100`, `Summer Party Mix`, `Bravo Hits`, `Promo Only`, `Various Artists`). El motor detecta patrones de compilación y busca el álbum de estudio / single original más antiguo en MusicBrainz / iTunes para evitar poner año `2024` a un clásico de `2004`.
2. **`releasedate` ausente en `album.getInfo`:** Last.fm a menudo omite `releasedate` (y **nunca** se debe usar `wiki.published`, que es la fecha de edición del artículo wiki, no del disco). Cuando falta `releasedate` en Last.fm, se consulta **MusicBrainz** (usando el `mbid` devuelto por Last.fm o búsqueda por grabación) y/o **iTunes Search API** (ambos gratuitos, sin API key adicional), salvo que el usuario fuerce `--lastfm-only`.
3. **Imágenes placeholder de Last.fm:** Se bloquean explícitamente hashes vacíos/estrella (`2a96cbd8b46e442fc41c2b86b821562f`, `c6f59c1e5e7240a4c0d427abd71f3dbb`, etc.) y URLs sin imagen real, recurriendo a Cover Art Archive / iTunes cuando Last.fm no entrega portada válida.
4. **Normalización para cabina y CDJs:** Todas las portadas descargadas se validan por magic bytes y se normalizan con `ffmpeg` a **JPEG baseline estándar (`image/jpeg`, máx. 600×600 por defecto)** para garantizar carga instantánea en **CDJ-2000NXS2, CDJ-3000, XDJ, Rekordbox, Serato DJ Pro, VirtualDJ y Engine DJ**.

---

## 5. Niveles de Confianza y Banderas QA

| Nivel | Significado | Escritura por Defecto (`--min-confidence HIGH`) |
| --- | --- | --- |
| `HIGH` | Coincidencia exacta/normalizada de artista y título (o remix oficial verificado), álbum no compilatorio, sin conflictos graves. | **Propuesto para escritura** tras aprobación del usuario. |
| `MEDIUM` | Coincidencia vía `BASE_TRACK_FALLBACK` sobre remix/bootleg, match fuzzy, compilación sospechosa no reemplazada, conflicto de época con carpeta de Parte 1 o deriva de año `>= 4` años respecto al tag existente. | **Revisión manual en Punto de Control** (se aplica solo si el usuario aprueba `--min-confidence MEDIUM` o casos específicos). |
| `LOW` / `NO_MATCH` | Sin coincidencia fiable o homónimo dudoso. | **Nunca se escribe automáticamente.** |
| `SKIP_NON_CATALOG` / `UNSUPPORTED_FORMAT_WAV` | Transición, mashup, party break o archivo WAV. | **Omitido de forma segura.** |

---

## 6. Modos de Escritura y Preservación Forense de Tags

- **Campos exclusivamente permitidos:** `cover` (`APIC` / `covr` / `Picture`), `year` (`TDRC` / `TYER` / `©day` / `date`), `album` (`TALB` / `©alb` / `album`).
- **Campos 100% intocables:** `artist`, `title`, `genre`, `bpm`, `key`, `comment`, `grouping`, `TXXX`, `TSOP`, **todos los frames Serato `GEOB`**, y el nombre del archivo.
- **Modos (`--mode`):**
  - `smart` *(recomendado por defecto)*: completa campos faltantes **y** reemplaza valores basura de DJ pools en `album` (ej. `"BPM Supreme"`, `"DJcity"`, `"Unknown"`, URLs) o años inválidos, manteniendo intactos álbumes/años válidos que ya existan.
  - `fill-missing`: estrictamente solo llena campos vacíos (nunca sobreescribe un álbum, año o carátula existente).
  - `overwrite`: reemplaza los campos seleccionados (`--fields cover,year,album`) con los metadatos oficiales verificados.
- **Integridad de audio y rollback:** Nunca llamar a `update_to_v23()` en `mutagen`. Respaldo lossless obligatorio en bóveda SHA256 fuera de `<DIR_MUSICA>`, verificación MD5/PCM + snapshot de tags no-objetivo en cada archivo y comando `rollback` 100% reversible.
