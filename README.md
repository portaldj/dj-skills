# Portal DJ — DJ Skills

Monorepo oficial de **Agent Skills para DJs** mantenido por **Portal DJ**.

Reúne habilidades especializadas, deterministas y listas para uso **global** en agentes de IA compatibles con el estándar abierto [Agent Skills](https://agentskills.io) (**Google Antigravity**, **Claude Code**, **OpenAI Codex**, **Cursor**, **Gemini CLI**, entre otros), pensadas para automatizar tareas reales del flujo de trabajo de un DJ: curaduría musical, auditoría forense de audio/metadatos, organización de librerías para cabina (**Rekordbox, Serato DJ Pro, VirtualDJ, Engine DJ**), preparación de USBs y futuras herramientas de cabina.

Una vez instaladas globalmente, puedes invocar cualquier skill desde **cualquier carpeta o workspace** mediante su comando `/` (por ejemplo, `/dj-open-format-music-curator <ruta>`).

---

## Catálogo de Skills

| Skill | Comando global | Qué hace | Documentación |
| --- | --- | --- | --- |
| **`dj-open-format-music-curator`** | `/dj-open-format-music-curator <ruta>` | Auditoría forense de audio y metadatos (MD5 de stream + envolvente PCM en 3 ventanas), clasificación no destructiva en 12 categorías / 43 subcarpetas Open Format, prioridad Dirty sobre Clean, punto de control obligatorio y eliminación segura de carátulas preservando Serato `GEOB` y tags ID3/MP4 (con respaldo restaurable). | [Ver guía](skills/dj-open-format-music-curator/README.md) |

> Este repositorio está diseñado como un **monorepo extensible**: cada nueva skill para DJs se agrega como una carpeta autocontenida dentro de `skills/<nombre-de-la-skill>/`.

---

## Instalación Global

### Opción 1 — Con `npx skills` (más rápida y multi-agente)

Instala **todas** las skills del monorepo de forma global:

```bash
npx skills add portaldj/dj-skills -g
```

O instala solo una skill específica (o lista las disponibles):

```bash
npx skills add portaldj/dj-skills --list
npx skills add portaldj/dj-skills -s dj-open-format-music-curator -g
```

*(Si una skill usa scripts Python locales como `dj-open-format-music-curator`, verifica sus dependencias ejecutando su preflight: `python3 ~/.agents/skills/dj-open-format-music-curator/scripts/check_env.py`.)*

---

### Opción 2 — Clonando el monorepo + instalador automático (recomendada si quieres configurar `.venv` automáticamente)

El instalador raíz detecta automáticamente tus agentes instalados (`~/.gemini/config/skills`, `~/.claude/skills`, `~/.agents/skills`, `~/.codex/skills`, `~/.cursor/skills`), instala las skills globalmente y prepara el entorno virtual Python `.venv` cuando una skill lo requiere.

**macOS / Linux:**

```bash
git clone https://github.com/portaldj/dj-skills.git
cd dj-skills
./install.sh
```

**Windows (PowerShell):**

```powershell
git clone https://github.com/portaldj/dj-skills.git
cd dj-skills
.\install.ps1
```

#### Opciones útiles del instalador

```bash
# Listar todas las skills incluidas en el monorepo
./install.sh --list

# Instalar solo una skill específica
./install.sh --skill dj-open-format-music-curator

# Elegir un agente específico (antigravity, claude, codex, cursor, agents o all)
./install.sh --agent antigravity
./install.sh --agent claude
./install.sh --agent all

# Instalar mediante enlace simbólico (actualiza todas las skills con un simple 'git pull')
./install.sh --agent antigravity --symlink
```

*(En Windows PowerShell usa `-List`, `-Skill <nombre>`, `-Agent <agente>`, `-Target <ruta>`.)*

---

### Opción 3 — Enlace directo con `skills.json` (Google Antigravity)

Si prefieres mantener el monorepo en una carpeta fija (por ejemplo `~/dj-skills`) y que Antigravity descubra automáticamente todas las skills presentes y futuras al hacer `git pull`, agrega la ruta a `~/.gemini/config/skills.json`:

```json
{
  "entries": [
    { "path": "~/dj-skills/skills" }
  ]
}
```

---

## Cómo usarlas

1. Reinicia tu agente de IA si ya estaba abierto para que cargue las skills recién instaladas.
2. Desde **cualquier proyecto o carpeta**, invoca la skill con `/` seguido de su nombre y la ruta o contexto correspondiente:

```text
# macOS (carpeta local o pendrive USB)
/dj-open-format-music-curator ~/Music/Pack_DJ_Abril
/dj-open-format-music-curator "/Volumes/USB DJ/Descargas 2026"

# Linux
/dj-open-format-music-curator ~/Musica/Pool_Noviembre

# Windows
/dj-open-format-music-curator "D:\Musica\Pack Open Format"
```

También puedes activarlas en lenguaje natural (por ejemplo: *"Audita y organiza mi carpeta de música DJ en `/Volumes/USB/Pack`"*); el agente cargará automáticamente la skill correspondiente.

---

## Requisitos comunes

Dependiendo de cada skill, pueden requerirse herramientas locales estándar (el comando `check_env.py` de cada skill verifica todo automáticamente antes de empezar):

- **Python 3.9+**
- **FFmpeg** en `PATH`:
  - **macOS:** `brew install ffmpeg`
  - **Linux (Debian/Ubuntu):** `sudo apt install ffmpeg`
  - **Windows:** `winget install Gyan.FFmpeg`
- Dependencias Python declaradas en el `requirements.txt` de cada skill (instaladas automáticamente en `.venv` por `./install.sh` / `.\install.ps1`).

---

## Principios de seguridad del ecosistema Portal DJ

Todas las skills de este monorepo siguen reglas estrictas pensadas para proteger librerías reales de cabina:

- **Alcance físico estricto:** nunca se mueven, alteran ni eliminan archivos fuera de la ruta objetivo autorizada por el usuario.
- **No destructivo por defecto:** las reorganizaciones usan cuarentenas seguras (`_REVISION/`) y generan manifiestos de rollback 100% reversibles.
- **Puntos de control obligatorios:** ninguna operación sobre etiquetas, carátulas o eliminación de archivos corre sin confirmación explícita del usuario.
- **Cero contaminación de USBs/librerías:** los reportes, manifiestos y respaldos se guardan fuera de la carpeta de música (`~/.dj-open-format-curator/...`).

---

## Estructura del monorepo

```text
dj-skills/
├── README.md                              # Guía general del monorepo y catálogo de skills
├── install.sh                             # Instalador global del monorepo (macOS / Linux)
├── install.ps1                            # Instalador global del monorepo (Windows PowerShell)
├── .gitignore
└── skills/
    └── dj-open-format-music-curator/
        ├── SKILL.md                       # Contrato y flujo de la skill para el agente
        ├── README.md                      # Documentación detallada de la skill
        ├── requirements.txt               # Dependencias Python (mutagen)
        ├── install.sh / install.ps1       # Instaladores individuales
        ├── references/
        │   └── approved-taxonomy.md       # Taxonomía Open Format (12 categorías / 43 subcarpetas)
        └── scripts/
            ├── check_env.py               # Preflight multiplataforma
            ├── audit_library.py           # Fase 1A: auditoría forense solo lectura
            ├── organize_library.py        # Fase 1B: validación, QA, movimiento y rollback
            └── strip_covers_safe.py       # Fase 2: piloto, limpieza segura y restauración
```

---

## Cómo agregar una nueva skill al monorepo

1. Crea una carpeta en `skills/<nombre-de-la-skill>/` (en minúsculas y con guiones, coincidiendo exactamente con el campo `name` del frontmatter).
2. Incluye `SKILL.md` con frontmatter estándar (`name`, `description`, `compatibility`, `metadata`) y usa siempre `<SKILL_DIR>` relativo a la ubicación donde se carga la skill (nunca rutas locales fijas).
3. Añade `README.md`, `requirements.txt` (si usa Python), `scripts/` y `references/` según corresponda.
4. Regístrala en la tabla del **Catálogo de Skills** de este `README.md`.

El instalador raíz (`install.sh` / `install.ps1`) y `npx skills add portaldj/dj-skills` descubrirán la nueva skill automáticamente.

---

Hecho por **Portal DJ** para la comunidad DJ.
