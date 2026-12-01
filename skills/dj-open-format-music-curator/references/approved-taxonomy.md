# Taxonomía y Criterios Aprobados — DJ Open Format Music Curator

> **Regla de Gobernanza:** Esta taxonomía y sus criterios constituyen el estándar base bloqueado de esta skill. No se deben crear categorías nuevas, renombrar carpetas existentes ni alterar las reglas de prioridad Clean/Dirty o de duplicados sin consultar y obtener aprobación expresa del usuario. Las subcarpetas vacías NO se crean en disco.

---

## 1. Orden Exacto de Precedencia en Clasificación

Para clasificar cualquier track sin contradicciones, evaluar las capas **estrictamente en este orden**:

1. **Cuarentena de Duplicados Confirmados** (`_REVISION/02_Duplicados_Detectados`):
   - Stream de audio MD5 100% bit-idéntico (excepto pares `Clean` + `Dirty`, que se resuelven en el paso 2).
   - O envolvente PCM verificada en **tres ventanas** (inicio 0–15 s, centro y últimos 15 s) con `MAE <= 0.02` (captura copias re-codificadas entre pools o distinto bitrate/codec, ej. `.m4a` 320k vs `.mp3` 128k).
   - Se conserva siempre la copia de mayor puntuación de calidad y se aparta la copia inferior.
2. **Prioridad Dirty sobre Clean** (`_REVISION/01_Clean_Apartadas`):
   - Se aparta la versión `Clean` **solo** si existe la versión `Dirty` de la **misma edición exacta** (ver Sección 4).
3. **Tracks no verificables con certeza** (`_REVISION/03_Pendientes_Identificacion`):
   - Sin género en tags y sin confirmación confiable tras investigación web. Nunca adivinar.
4. **Bloque Estacional Navidad / Año Nuevo** (`09_Navidad_y_Holiday/`):
   - Villancicos, temas de Navidad/Nochebuena/Fin de Año y Christmas/Navidad DJ Edits.
5. **Herramientas Especializadas Open Format**:
   - `10_Transitions/`: Cambios reales de BPM (`Up BPM` / `Down BPM`, salto `>= 4 BPM` en contexto de transición/segue/mashup) o `Segues / Wordplays` (incluyendo cambios de género sin salto grande de BPM, ej. `Reggaeton To Salsa`).
   - `12_DJ_Tools/`: Exclusivamente **Acapellas standalone** (`(Acap)`, `(DJ City Acap - DIY)`, `(Clean Acapella)`), **Instrumentals standalone** (`(Inst)`, `(Instrumental)`) y **Party Breaks / Halloween Open Shows**.
     - **NUNCA** mover aquí tracks con `Acapella Intro`, `Acapella Out`, `Acapella Starter`, `Acapella Break`, `Breakdown Acapella`, `Hook First` o `Percapella`: son canciones completas listas para mezclar y pertenecen a su carpeta de género.
   - `11_Mashups_y_Bootlegs/`: Exclusivamente cruces **multi-canción** (`Song A vs Song B`, `Song A X Song B`, `Mashup`, `Multiblend`, `Smashup`, `Club Smasher` con 2+ temas). Un remix/bootleg de **una sola canción** va en la carpeta del género del remix.
6. **Género Reproducible del Remix/Edit (Regla Remix-Genre-First)**:
   - Un DJ mezcla por el ritmo/energía **del archivo que suena**, no por la discografía habitual del artista original.
   - Si el título/archivo indica explícitamente un género de remix (`Afro House Remix`, `Guaracha Remix`, `Salsa Version`, `Bachata Remix`, `Mambo Remix`, `Dembow Remix`, `Moombahton ReWork`, `Hardtechno Remix`, `Reggae Remix`, `Tech House Remix`), prevalece **siempre** el género del remix.
7. **Género y Subgénero Principal del Track**:
   - Cruzar artista + título + año + BPM + etiqueta del pool DJ + verificación web cuando falte género o sea genérico (`Latin`, `Urban`, `Dance`, `Club`, `00s`, `Other`).

---

## 2. Catálogo Completo de las 12 Categorías + 43 Subcarpetas + `_REVISION`

### `01_Urbano_Latino/`
| Subcarpeta | Criterios de Inclusión | Referencia BPM / Notas |
| --- | --- | --- |
| `01_Reggaeton_Actual` | Reggaetón comercial/urbano moderno (~2016–actualidad), perreo nuevo, remixes de reggaetón contemporáneo (Bad Bunny, Feid, Karol G, Rauw Alejandro, Myke Towers, Blessd, Ryan Castro, Quevedo, Omar Courtz, etc.). | ~82–105 BPM. Si un track de artista urbano es Trap, Dembow, Reparto, Salsa, Afro House o Guaracha, va a su carpeta correspondiente. |
| `02_Reggaeton_Old_School` | Clásicos de perreo y reggaetón clásico (~1990s–2015: Daddy Yankee clásico, Don Omar, Wisin & Yandel, Héctor El Father, Plan B, Tego Calderón, Zion & Lennox clásicos, Alexis & Fido, Baby Rasta, Tito El Bambino, Ñengo Flow clásico, etc.) y sus edits/intros/breaks modernos. | ~85–102 BPM. Incluye edits recientes (JPTheDJ, DJ Danny, Alex VIP) de clásicos old school. |
| `03_Latin_Trap` | Trap latino / rap urbano en español (Anuel AA trap, Eladio Carrión, Hades66, Bryant Myers, Luar La L, De La Ghetto trap, Duki, Bizarrap trap, Bad Bunny trap, etc.). | ~65–85 / 130–160 BPM (half-time). |
| `04_Dembow` | Dembow dominicano y remixes Dembow (El Alfa, Tokischa, Bulin 47, Ceky Viciny, Chimbala, Rochy RD, Yomel El Meloso, Angel Dior, Braulio Fogon, etc.). | ~112–138 BPM. |
| `05_Reparto_y_RKT` | Reparto cubano (Bebeshito, Charly & Johayron, Dany Ome, Kevincito El 13, Oniel Bebeshito, Jacob Forever reparto, El Chacal reparto, etc.) y RKT / Turreo argentino (L-Gante, Callejero Fino, remixes RKT). | ~95–116 BPM. |

### `02_Tropical_y_Caribe_Latino/`
| Subcarpeta | Criterios de Inclusión | Referencia BPM / Notas |
| --- | --- | --- |
| `01_Salsa` | Salsa clásica, romántica, salsa choke, timba y **Salsa Remixes/Versions** de canciones pop o urbanas. | ~85–108 / 170–210 BPM. |
| `02_Bachata` | Bachata tradicional, urbana/moderna (Aventura, Romeo Santos, Prince Royce, Dalvin La Melodía, Luis Vargas, Zacarías Ferreira) y **Bachata Remixes**. | ~112–140 BPM. |
| `03_Merengue` | Merengue clásico, típico y romántico (Wilfrido Vargas, Juan Luis Guerra merengue, Elvis Crespo, Olga Tañón, Eddy Herrera, El Blachy, Sergio Vargas, Hermanos Rosario) y **Merengue Remixes**. | ~125–165 BPM. |
| `04_Mambo_y_Merengue_Urbano` | Mambo de calle / Merengue urbano / Merengue electrónico (Omega, Fuego, Oro Sólido mambo, Ala Jaza, El Cata, y **Mambo Remixes** de Olix DJ / DJ Danny / etc.). | ~105–135 BPM. |
| `05_Cumbia` | Cumbia mexicana, colombiana, sonidera, villera, tex-mex cumbia (Selena, Los Ángeles Azules, Margarita, Aarón y Su Grupo Ilusión, Sonora Dinamita, Rodolfo Aicardi, Bobby Pulido, Grupo Frontera cumbia) y **Cumbia ReDrums/Remixes**. | ~80–108 BPM. |
| `06_Punta_y_Folclore` | Punta hondureña/garífuna (Kazzabe, El Chevo, Banda Blanca), marimba centroamericana, vallenato/joropo/folclore latino bailable. | Variable según estilo regional. |

### `03_Regional_Mexicano/` *(nivel directo)*
- Corridos tumbados y tradicionales, Banda sinaloense, Norteño, Sierreño, Quebradita, Zapateado y 3Ball (Fuerza Regida, Peso Pluma, Junior H, Natanael Cano, Xavi, Luis R Conriquez, Banda MS, Banda Machos, El Bebeto, Grupo Firme, Carín León regional).
- **Excepción:** Si el tema es explícitamente Cumbia (`02_Tropical_y_Caribe_Latino/05_Cumbia`), Guaracha Remix (`04_Electronica_y_Dance/04_Guaracha_y_Latin_Club`) o Navidad (`09_Navidad_y_Holiday/03_Pop_Regional_y_Clasicos_Navidad`), priorizar esa función.

### `04_Electronica_y_Dance/`
| Subcarpeta | Criterios de Inclusión | Referencia BPM / Notas |
| --- | --- | --- |
| `01_House_y_Tech_House` | House comercial, Tech House, Bass House, Vocal House, Disco House y remixes Tech House (FISHER, PAWSA, John Summit, Dom Dolla, Mau P, Chris Lake, A-Trak, etc.). | ~122–132 BPM. |
| `02_Afro_House` | Afro House, Afro Tech, Afro Latin House y **Afro House Remixes** de clásicos o temas latinos (Keinemusik, Caiiro, Hugel afro, Rob Rivera Afro House, Olix DJ Afro Remix, etc.). | ~118–126 BPM. |
| `03_Latin_House_y_Tribal` | Latin House, Tribal House, Salsa House, Samba House (Andruss, Gregor Salto, Jesús Fernández, Sak Noel house, Tom & Collins, Flagrant Drvms, etc.). | ~122–130 BPM. |
| `04_Guaracha_y_Latin_Club` | Guaracha, Aleteo, Zapateo electrónico, Electro-Latino de club, Funk Brasileño / Baile Funk club (Víctor Cárdenas, Aleteo Beatz, Fumaratto, DJ Morphius, remixes Guaracha). | ~126–150 BPM. |
| `05_EDM_Dance_y_Club_Remixes` | Big Room, Electro House, Festival EDM, Future House, Drum & Bass, Hard Techno, Jersey Club y remixes de pista EDM sobre Hip Hop/Pop/Latino. | ~126–175 BPM. |
| `06_Moombahton` | Moombahton, Moombahcore y **Moombahton ReWorks / Remixes** (DJ Snake, Major Lazer, Dillon Francis, Happy Colors, Sak Noel moombah, BPMLatino / BPM Supreme Moombahton ReWorks). | ~100–115 BPM. |

### `05_Hip_Hop_y_RnB/`
| Subcarpeta | Criterios de Inclusión | Referencia BPM / Notas |
| --- | --- | --- |
| `01_Hip_Hop_Actual` | Hip Hop, Rap y Trap anglo contemporáneo (~2015–actualidad: Drake, Travis Scott, Future, Kendrick Lamar, GloRilla, Sexyy Red, BigXthaPlug, Don Toliver, Yung Miami, Key Glock, Megan Thee Stallion, etc.). | ~65–105 / 130–160 BPM. |
| `02_Hip_Hop_y_RnB_Throwbacks` | Clásicos de Hip Hop y R&B (~1980s–2014: 50 Cent, Snoop Dogg, Dr. Dre, Juvenile, Missy Elliott, Usher, Aaliyah, Craig David, Blackstreet, OutKast, Lil Wayne clásico, etc.) y sus edits/re-fixes. | ~80–115 BPM. |
| `03_RnB_Actual` | R&B moderno y Neo-Soul contemporáneo (SZA, Ella Mai, Leon Thomas, Snoh Aalegra, Bryson Tiller, Summer Walker, Gabzy, Vory, etc.). | ~60–105 BPM. |
| `04_UK_Rap_y_Drill` | UK Rap, UK Drill, Grime y Afroswing británico (Central Cee, Skepta, Tion Wayne, NSG, Dave, Headie One, 163Margs, Booter Bee, Novelist, etc.). | ~135–146 BPM (o half-time ~70). |

### `06_Afrobeats_Reggae_y_Caribe/`
| Subcarpeta | Criterios de Inclusión | Referencia BPM / Notas |
| --- | --- | --- |
| `01_Afrobeats_y_Amapiano` | Afrobeats, Afropop, Afro-fusion (Burna Boy, Wizkid, Rema, Davido, Asake, Tyla, Adekunle Gold, Ayra Starr) y Amapiano (Kabza De Small, Musa Keys, Uncle Waffles) incluyendo fusiones latinas de corte Afrobeats (ej. W Sound Afrobeats). | ~98–118 BPM. |
| `02_Dancehall_y_Basshall` | Dancehall moderno y clásico de pista, Shatta, Basshall, Dancehall Urbano y **Dancehall Remixes** (Vybz Kartel, Sean Paul, Shenseea, Skillibeng, Aidonia, Popcaan, Kybba, Busy Signal, etc.). | ~92–112 BPM. |
| `03_Reggae_Classics` | Reggae Roots, Lovers Rock, Dub y clásicos del reggae (Bob Marley, Ini Kamoze, Musical Youth, UB40, Inner Circle, Damian Marley reggae) + **Reggae Remixes**. | ~70–95 / 140–170 BPM. |
| `04_Soca` | Soca, Power Soca, Groovy Soca y Bouyon caribeño (Machel Montano, Kes, Bunji Garlin, Patrice Roberts, Asa Bantan, GBM Nutron, Tian Winter). | ~115–165 BPM. |

### `07_Pop_Rock_y_Classics/`
| Subcarpeta | Criterios de Inclusión | Referencia BPM / Notas |
| --- | --- | --- |
| `01_Latin_Pop` | Pop latino comercial y clásico bailable (Shakira pop, Sebastián Yatra, Danny Ocean, Álvaro Soler, Luis Miguel pop, Ricardo Montaner, Chayanne, Morat, Camilo, Yami Safdie, etc.). | ~90–130 BPM. |
| `02_Pop_Anglo_y_Classics` | Pop internacional / Top 40, Disco, Funk y clásicos anglo de pista (Dua Lipa, The Weeknd, Bruno Mars, Bee Gees, Fergie, Tove Lo, Michael Jackson, Madonna, ABBA, Queen) cuando NO son un club/EDM/House remix. | ~95–130 BPM. |
| `03_Rock_en_Espanol` | Rock en español, Pop-Rock latino y Ska/Alterlatino de fiesta (Maná, Soda Stereo, Hombres G, Enanitos Verdes, Los Prisioneros, Caramelos de Cianuro, Los Fabulosos Cadillacs, Molotov original, Café Tacvba, etc.). | ~95–155 BPM. |

### `08_Internacional_y_World/`
| Subcarpeta | Criterios de Inclusión | Referencia BPM / Notas |
| --- | --- | --- |
| `01_Desi_Bollywood_y_Punjabi` | Bollywood, Punjabi, Bhangra y Desi Edits (A.R. Rahman, Diljit Dosanjh, Karan Aujla, AP Dhillon, Tesher, remixes Desi). | Variable. |
| `02_Deutschrap_y_Euro_Urban` | Rap/urbano alemán, francés, italiano o neerlandés (Luciano, Jazeek, Reezy, Sido, Apache 207, Jul, Aya Nakamura, Gims, etc.). | Variable. |
| `03_J_Hip_Hop` | Hip Hop y urbano japonés (Shurkn Pap, WILYWNKA, Awich, Bad Hop, G PLANTS, etc.). | Variable. |

### `09_Navidad_y_Holiday/`
| Subcarpeta | Criterios de Inclusión |
| --- | --- |
| `01_Tropical_y_Cumbia_Navidena` | Salsa, Merengue, Cumbia, Parranda, Aguinaldo, Gaitas y Bachata de Navidad / Fin de Año (El Gran Combo, Héctor Lavoe, Willie Colón, Pastor López, Rodolfo Aicardi, Los Toros Band, Margarita, etc.). |
| `02_Urbano_y_Club_Christmas_Edits` | Open Shows navideños, Christmas Hype Edits, Dembow/Reggaetón/Guaracha/House con motivo de Navidad o Año Nuevo. |
| `03_Pop_Regional_y_Clasicos_Navidad` | Clásicos navideños anglo y latinos (Mariah Carey, Wham!, Michael Bublé, Luis Miguel Navidad, Banda MS / Fuerza Regida Navidad, villancicos pop/regionales). |

### `10_Transitions/`
| Subcarpeta | Criterios de Inclusión |
| --- | --- |
| `01_Subida_Up_BPM` | Transiciones de BPM ascendente (`BPM_origen < BPM_destino`, salto `>= 4 BPM`, ej. `95-128`, `98-130`, `102-126`). |
| `02_Bajada_Down_BPM` | Transiciones de BPM descendente (`BPM_origen > BPM_destino`, salto `>= 4 BPM`, ej. `128-95`, `130-75`, `152-113`). |
| `03_Segues_y_Wordplays` | Wordplay Segues, Tone Plays, Segues al mismo BPM (o diferencia `< 4 BPM`, ej. `97-98`) y cambios de género sin salto numérico explícito (`Reggaeton To Salsa`, `Cumbia To Corrido`). |

### `11_Mashups_y_Bootlegs/`
| Subcarpeta | Criterios de Inclusión |
| --- | --- |
| `01_Mashups_Latinos` | Mashups, blends y bootlegs multi-canción donde al menos uno de los temas centrales es latino/hispano. |
| `02_Mashups_Anglo_y_Club` | Mashups, blends, club smashers y bootlegs multi-canción de repertorio anglo / club internacional. |

### `12_DJ_Tools/`
| Subcarpeta | Criterios de Inclusión |
| --- | --- |
| `01_Acapellas` | **Únicamente** acapellas puras / DIY standalone (sin base rítmica completa). |
| `02_Instrumentals` | **Únicamente** instrumentales puros standalone. |
| `03_Party_Breaks_y_Halloween` | Party Breaks, Club Break Tools, scratches/hype tools y Open Shows de Halloween (apartados para evitar disparos accidentales fuera de temporada). |

### `_REVISION/` *(Cuarentena Segura — Cero Eliminación Automática)*
| Subcarpeta | Propósito |
| --- | --- |
| `01_Clean_Apartadas` | Versiones `Clean` apartadas exclusivamente porque su versión `Dirty` exacta quedó conservada en la librería principal. |
| `02_Duplicados_Detectados` | Copias duplicadas confirmadas por MD5 de stream de audio o envolvente PCM completo (`MAE <= 0.02`). |
| `03_Pendientes_Identificacion` | Tracks sin género/estilo verificable con certeza o géneros ajenos a la taxonomía aprobada pendientes de decisión del usuario. |

---

## 3. Criterios de Detección de Duplicados y Desempate de Calidad

1. **Escaneo obligatorio de audio real:** Ejecutar `ffmpeg -v error -i <file> -map 0:a:0 -c:a copy -f md5 -` sobre **toda** la colección (ignora diferencias en nombres, tags ID3 y carátulas).
2. **Verificación de re-codificados (3 ventanas PCM):** Para pares con mismo título/duración (`diff <= 1.5 s`) y distinto MD5 de stream (ej. `.m4a` vs `.mp3` o distinto encoder de pool), comparar el perfil RMS normalizado en:
   - **Inicio** (`0–15 s`) — detecta distintos intros/claps/acapella intros.
   - **Centro** (`20%–80%`) — verifica mismo cuerpo musical.
   - **Cierre** (últimos `15 s`) — detecta distintos outros/quick hits.
   Solo marcar como duplicado si `MAE <= 0.02` en las tres ventanas. Si el `MAE` está en zona gris (`0.02–0.04`, típico desfase de padding entre `BPM Supreme` y `BPMLatino`), conservar ambos y listarlos en los casos dudosos.
3. **Jerarquía para elegir la copia ganadora:**
   - Mayor bitrate efectivo (`320 kbps > 256 kbps > 192 kbps > 128 kbps`).
   - Penalizar nombres rotos o repetidos: sufijos `(1)`/`(2)`, doble extensión `.mp3.mp3`, artista duplicado en título, erratas evidentes de pool o ausencia de artista al inicio.
   - Preferir metadatos más ricos (género válido > BPM > año > comentario/key).
   - Preferir formato limpio estándar de pool con paréntesis bien cerrados.

---

## 4. Regla Detallada: Clean vs. Dirty

- **Caso A — Par exacto Dirty + Clean (`diff duración <= 5.0 s`, mismo edit):** Conservar `Dirty` en librería principal; mover `Clean` a `_REVISION/01_Clean_Apartadas`.
- **Caso B — Par fuzzy Dirty + Clean (errata tipográfica de pool como `Transtion` vs `Transition`, `Yung` vs `Young`, falta de `&`):** Si comparten título/edit y duración (`diff <= 1.0 s`) o envolvente equivalente, aplicar prioridad `Dirty` y documentar explícitamente cada par fuzzy en el informe.
- **Caso C — Solo existe versión Clean:** Conservarla en su carpeta musical principal.
- **Caso D — Trampa DJcity `(Clean)` vs archivo sin etiqueta:** En pools como DJcity (especialmente House/Dance), el archivo sin etiqueta suele ser el **Extended Club Mix (4–5 min)** y el `(Clean)` el **Radio Edit (2.5–3.5 min)** con diferencias de 25–145 s. **NO son duplicados ni equivalentes:** conservar ambos. Solo sustituir `(Clean)` por un archivo sin etiqueta cuando tengan la misma duración (`diff <= 1.0 s`) y esté confirmado que el archivo sin etiqueta es la versión explícita (ej. el mismo tema tiene `DJ City Intro Dirty` y `Clean`).
- **Caso E — Par Dirty + Clean con diferencia estructural (`> 5.0 s`) o distinto pool (`DJ City Intro Dirty` vs `Intro Clean` con diff de inicio/final > 0.05):** Conservar ambos en la librería principal y reportarlos en el apartado de casos dudosos.

---

## 5. Convenciones de Pools DJ y Falsos Positivos a Evitar

- **Pools frecuentes:** `DJcity`, `BPM Supreme`, `BPMLatino`, `Olix DJ` / `OlixDJ`, `DJ Danny`, `Alex VIP`, `DJ Maicol Remix`, `Cristhian Ariel`, `LeXeDIT`, `JPTheDJ`, `Muzik Junkies`, `Goodfellas`, `Tall Boys`, `KidCutUp`, `Eddie Boy`, `MarkCutz`, `DMS`.
- **Sufijos útiles en nombres:** Los comentarios o nombres suelen traer Camelot + BPM (`3A 99`, `12A 152`), indicadores de región (`(Latino)`, `(Europa, Latino)`) y tipos de edit (`Intro`, `Outro`, `Short Edit`, `Quick Hit`, `Hype`, `Slam`, `ReDrum`, `Break`, `Acapella In/Out`, `Steady Tempo`, `Direct`). **Nunca borrar ni truncar estos nombres durante la Fase 1.**
- **Falsos positivos prohibidos:**
  - Nunca usar coincidencias de subcadena sin límites de palabra y sin validar si pertenece al campo **artista** (ej. `"aventura"` dentro del título `"Una Aventura"`, `"fuego"` dentro de `"Donde Hubo Fuego"`, `"selena"` dentro de un mashup o `"leon thomas"` en un tema Hip Hop donde solo es colaborador).
  - Nunca tratar `Vol. 62-66` o `Vol. 0-66` como rango de transición BPM.
  - Nunca clasificar `(Acapella Intro)`, `(Acapella Starter)`, `(Acapella Break)` ni `(Acapella Out)` dentro de `12_DJ_Tools/01_Acapellas`.

---

## 6. Lista de Control QA Obligatoria Antes de Mover Archivos

1. **Anomalías de BPM:** Revisar tracks fuera del rango habitual de su carpeta (ej. track de 128 BPM en Reggaetón suele ser House/Guaracha/Dembow; track de 95 BPM en House suele ser Reggaetón/Moombahton/Hip Hop).
2. **Hermanos divididos:** Verificar si distintas versiones de la misma canción (`Original`, `Intro`, `Short Edit`, `Quick Hit`) terminaron en carpetas diferentes sin motivo de remix.
3. **Fugas de herramientas:** Verificar que ningún `(Acap)`/`(Inst)` puro quede en carpetas de género y que ningún `Acapella Intro` termine en `12_DJ_Tools/01_Acapellas`.
4. **Cero carpetas fuera de lista blanca y cero carpetas vacías.**
5. **Conteo exacto:** `Organizados + Clean_Apartadas + Duplicados + Pendientes == Total_Originales` (`0` archivos perdidos, `0` sueltos en raíz).
