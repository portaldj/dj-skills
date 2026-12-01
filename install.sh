#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_ROOT="${REPO_DIR}/skills"

AGENT="auto"
CUSTOM_TARGET=""
USE_SYMLINK=0
NO_VENV=0
FORCE_VENV=0
LIST_ONLY=0
SELECTED_SKILLS=()

usage() {
  cat <<EOF
Instalador global del monorepo 'Portal DJ — DJ Skills' (macOS / Linux)

Uso:
  ./install.sh [opciones]

Opciones:
  --list             Lista todas las skills disponibles en el monorepo y sale
  --skill <nombre>   Instala solo la skill indicada (puede repetirse).
                     Si se omite, instala TODAS las skills de ./skills/
  --agent <nombre>   Destino global: auto (default), antigravity, claude,
                     codex, cursor, agents, all
  --target <dir>     Directorio padre personalizado de skills
  --symlink          Crea enlaces simbólicos en lugar de copiar archivos
                     (ideal para actualizar todo el monorepo con 'git pull')
  --force-venv       Fuerza creación de .venv local en skills con requirements.txt
  --no-venv          No crea entornos virtuales .venv ni instala paquetes pip
  -h, --help         Muestra esta ayuda

Ejemplos:
  ./install.sh
  ./install.sh --list
  ./install.sh --skill dj-open-format-music-curator
  ./install.sh --agent antigravity --symlink
  ./install.sh --agent all
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --list)
      LIST_ONLY=1
      shift
      ;;
    --skill)
      [[ $# -ge 2 ]] || { echo "Error: --skill requiere un nombre." >&2; exit 1; }
      SELECTED_SKILLS+=("$2")
      shift 2
      ;;
    --agent)
      [[ $# -ge 2 ]] || { echo "Error: --agent requiere un valor." >&2; exit 1; }
      AGENT="$2"
      shift 2
      ;;
    --target)
      [[ $# -ge 2 ]] || { echo "Error: --target requiere una ruta." >&2; exit 1; }
      CUSTOM_TARGET="$2"
      shift 2
      ;;
    --symlink)
      USE_SYMLINK=1
      shift
      ;;
    --force-venv)
      FORCE_VENV=1
      shift
      ;;
    --no-venv)
      NO_VENV=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Opción desconocida: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

# Discover available skills inside ./skills/
AVAILABLE_SKILLS=()
if [[ -d "${SKILLS_ROOT}" ]]; then
  for d in "${SKILLS_ROOT}"/*; do
    if [[ -d "${d}" && -f "${d}/SKILL.md" ]]; then
      AVAILABLE_SKILLS+=("$(basename "${d}")")
    fi
  done
fi

if [[ ${#AVAILABLE_SKILLS[@]} -eq 0 ]]; then
  echo "No se encontraron skills válidas dentro de ${SKILLS_ROOT}." >&2
  exit 1
fi

if [[ "${LIST_ONLY}" -eq 1 ]]; then
  echo "Skills disponibles en Portal DJ — DJ Skills:"
  for s in "${AVAILABLE_SKILLS[@]}"; do
    echo "  - ${s}  (/${s})"
  done
  exit 0
fi

# Resolve which skills to install
SKILLS_TO_INSTALL=()
if [[ ${#SELECTED_SKILLS[@]} -eq 0 ]]; then
  SKILLS_TO_INSTALL=("${AVAILABLE_SKILLS[@]}")
else
  for req in "${SELECTED_SKILLS[@]}"; do
    if [[ ! -f "${SKILLS_ROOT}/${req}/SKILL.md" ]]; then
      echo "Error: la skill '${req}' no existe en ${SKILLS_ROOT}." >&2
      echo "Skills disponibles: ${AVAILABLE_SKILLS[*]}" >&2
      exit 1
    fi
    SKILLS_TO_INSTALL+=("${req}")
  done
fi

# Generic fallback installer for future pure-markdown skills without their own install.sh
resolve_dest_parents() {
  local -a parents=()
  if [[ -n "${CUSTOM_TARGET}" ]]; then
    parents+=("${CUSTOM_TARGET}")
  else
    case "${AGENT}" in
      antigravity) parents+=("${HOME}/.gemini/config/skills") ;;
      claude)      parents+=("${HOME}/.claude/skills") ;;
      codex)       parents+=("${HOME}/.codex/skills") ;;
      cursor)      parents+=("${HOME}/.cursor/skills") ;;
      agents)      parents+=("${HOME}/.agents/skills") ;;
      all)
        parents+=(
          "${HOME}/.gemini/config/skills"
          "${HOME}/.claude/skills"
          "${HOME}/.agents/skills"
          "${HOME}/.codex/skills"
          "${HOME}/.cursor/skills"
        )
        ;;
      auto)
        [[ -d "${HOME}/.gemini/config" || -d "${HOME}/.gemini" ]] && parents+=("${HOME}/.gemini/config/skills")
        [[ -d "${HOME}/.claude" ]] && parents+=("${HOME}/.claude/skills")
        [[ -d "${HOME}/.agents" ]] && parents+=("${HOME}/.agents/skills")
        [[ -d "${HOME}/.codex" ]] && parents+=("${HOME}/.codex/skills")
        [[ -d "${HOME}/.cursor" ]] && parents+=("${HOME}/.cursor/skills")
        if [[ ${#parents[@]} -eq 0 ]]; then
          parents+=("${HOME}/.gemini/config/skills")
        fi
        ;;
      *)
        echo "Agente no reconocido: '${AGENT}'." >&2
        exit 1
        ;;
    esac
  fi
  printf '%s\n' "${parents[@]}"
}

install_generic_skill() {
  local skill_name="$1"
  local src="${SKILLS_ROOT}/${skill_name}"
  echo "=== Instalando skill global: ${skill_name} ==="
  while IFS= read -r parent; do
    mkdir -p "${parent}"
    local dst="${parent}/${skill_name}"
    if [[ "${USE_SYMLINK}" -eq 1 ]]; then
      rm -rf "${dst}"
      ln -s "${src}" "${dst}"
      echo "[SYMLINK] ${dst} -> ${src}"
    else
      rm -rf "${dst}"
      cp -R "${src}" "${dst}"
      find "${dst}" -name ".DS_Store" -delete 2>/dev/null || true
      echo "[COPIADO] ${dst}"
    fi
  done < <(resolve_dest_parents)
}

FORWARD_ARGS=(--agent "${AGENT}")
[[ -n "${CUSTOM_TARGET}" ]] && FORWARD_ARGS+=(--target "${CUSTOM_TARGET}")
[[ "${USE_SYMLINK}" -eq 1 ]] && FORWARD_ARGS+=(--symlink)
[[ "${NO_VENV}" -eq 1 ]] && FORWARD_ARGS+=(--no-venv)
[[ "${FORCE_VENV}" -eq 1 ]] && FORWARD_ARGS+=(--force-venv)

echo "=================================================="
echo "  Portal DJ — DJ Skills (Instalador Monorepo)"
echo "=================================================="
echo "Skills seleccionadas (${#SKILLS_TO_INSTALL[@]}): ${SKILLS_TO_INSTALL[*]}"
echo ""

FAILURES=0
for skill in "${SKILLS_TO_INSTALL[@]}"; do
  skill_installer="${SKILLS_ROOT}/${skill}/install.sh"
  if [[ -x "${skill_installer}" ]]; then
    if ! "${skill_installer}" "${FORWARD_ARGS[@]}"; then
      FAILURES=$((FAILURES + 1))
    fi
  elif [[ -f "${skill_installer}" ]]; then
    if ! bash "${skill_installer}" "${FORWARD_ARGS[@]}"; then
      FAILURES=$((FAILURES + 1))
    fi
  else
    install_generic_skill "${skill}"
  fi
  echo ""
done

if [[ "${FAILURES}" -gt 0 ]]; then
  echo "Instalación terminada con ${FAILURES} advertencia(s)/dependencia(s) pendiente(s)." >&2
  exit 1
fi

echo "Todas las skills seleccionadas quedaron instaladas globalmente."
