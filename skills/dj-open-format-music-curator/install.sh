#!/usr/bin/env bash
set -euo pipefail

SKILL_NAME="dj-open-format-music-curator"
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

AGENT="auto"
CUSTOM_TARGET=""
USE_SYMLINK=0
NO_VENV=0
FORCE_VENV=0

usage() {
  cat <<EOF
Instalador global de la skill '${SKILL_NAME}' (macOS / Linux)

Uso:
  ./install.sh [opciones]

Opciones:
  --agent <nombre>   Destino global: auto (default), antigravity, claude,
                     codex, cursor, agents, all
  --target <dir>     Directorio padre personalizado de skills
                     (instala en <dir>/${SKILL_NAME})
  --symlink          Crea un enlace simbólico en lugar de copiar archivos
                     (ideal si actualizas con 'git pull')
  --force-venv       Crea .venv local e instala requirements.txt aunque
                     'mutagen' ya exista en el Python del sistema
  --no-venv          No crea entorno virtual .venv ni instala paquetes pip
  -h, --help         Muestra esta ayuda

Ejemplos:
  ./install.sh
  ./install.sh --agent antigravity
  ./install.sh --agent claude --symlink
  ./install.sh --agent all
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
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

# Determine destination parent skill directories
DEST_PARENTS=()
if [[ -n "${CUSTOM_TARGET}" ]]; then
  DEST_PARENTS+=("${CUSTOM_TARGET}")
else
  case "${AGENT}" in
    antigravity) DEST_PARENTS+=("${HOME}/.gemini/config/skills") ;;
    claude)      DEST_PARENTS+=("${HOME}/.claude/skills") ;;
    codex)       DEST_PARENTS+=("${HOME}/.codex/skills") ;;
    cursor)      DEST_PARENTS+=("${HOME}/.cursor/skills") ;;
    agents)      DEST_PARENTS+=("${HOME}/.agents/skills") ;;
    all)
      DEST_PARENTS+=(
        "${HOME}/.gemini/config/skills"
        "${HOME}/.claude/skills"
        "${HOME}/.agents/skills"
        "${HOME}/.codex/skills"
        "${HOME}/.cursor/skills"
      )
      ;;
    auto)
      [[ -d "${HOME}/.gemini/config" || -d "${HOME}/.gemini" ]] && DEST_PARENTS+=("${HOME}/.gemini/config/skills")
      [[ -d "${HOME}/.claude" ]] && DEST_PARENTS+=("${HOME}/.claude/skills")
      [[ -d "${HOME}/.agents" ]] && DEST_PARENTS+=("${HOME}/.agents/skills")
      [[ -d "${HOME}/.codex" ]] && DEST_PARENTS+=("${HOME}/.codex/skills")
      [[ -d "${HOME}/.cursor" ]] && DEST_PARENTS+=("${HOME}/.cursor/skills")
      if [[ ${#DEST_PARENTS[@]} -eq 0 ]]; then
        DEST_PARENTS+=("${HOME}/.gemini/config/skills")
      fi
      ;;
    *)
      echo "Agente no reconocido: '${AGENT}'. Usa: auto, antigravity, claude, codex, cursor, agents o all." >&2
      exit 1
      ;;
  esac
fi

# Find Python 3.9+
PYTHON_BIN=""
for cand in python3 python; do
  if command -v "${cand}" >/dev/null 2>&1; then
    if "${cand}" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" 2>/dev/null; then
      PYTHON_BIN="$(command -v "${cand}")"
      break
    fi
  fi
done

if [[ -z "${PYTHON_BIN}" ]]; then
  echo "Error: se requiere Python 3.9 o superior en PATH." >&2
  exit 1
fi

copy_skill_tree() {
  local src="$1"
  local dst="$2"
  rm -rf "${dst}"
  mkdir -p "${dst}/scripts" "${dst}/references"
  for f in SKILL.md README.md requirements.txt install.sh install.ps1; do
    [[ -f "${src}/${f}" ]] && cp "${src}/${f}" "${dst}/${f}"
  done
  cp "${src}/references/"*.md "${dst}/references/"
  cp "${src}/scripts/"*.py "${dst}/scripts/"
  chmod +x "${dst}/install.sh" "${dst}/scripts/"*.py 2>/dev/null || true
}

setup_venv_if_needed() {
  local skill_path="$1"
  [[ "${NO_VENV}" -eq 1 ]] && return 0

  if [[ "${FORCE_VENV}" -eq 0 ]] && "${PYTHON_BIN}" -c "import mutagen" 2>/dev/null; then
    echo "  [OK] 'mutagen' ya está disponible en ${PYTHON_BIN}."
    return 0
  fi

  local venv_dir="${skill_path}/.venv"
  if [[ ! -x "${venv_dir}/bin/python" ]]; then
    echo "  -> Creando entorno virtual aislado en ${venv_dir}..."
    "${PYTHON_BIN}" -m venv "${venv_dir}"
  fi
  echo "  -> Instalando dependencias desde requirements.txt..."
  "${venv_dir}/bin/pip" install --quiet --upgrade pip >/dev/null 2>&1 || true
  "${venv_dir}/bin/pip" install --quiet -r "${skill_path}/requirements.txt"
  echo "  [OK] Dependencias instaladas en ${venv_dir}."
}

INSTALLED_PATHS=()
echo "=== Instalando skill global: ${SKILL_NAME} ==="
echo "Origen: ${SOURCE_DIR}"
echo ""

for parent in "${DEST_PARENTS[@]}"; do
  mkdir -p "${parent}"
  dest="${parent}/${SKILL_NAME}"

  real_src="$(cd "${SOURCE_DIR}" && pwd -P)"
  real_dst=""
  if [[ -e "${dest}" ]]; then
    real_dst="$(cd "${dest}" 2>/dev/null && pwd -P || true)"
  fi

  if [[ -n "${real_dst}" && "${real_src}" == "${real_dst}" ]]; then
    echo "[SKIP COPY] Ya estás instalado directamente en ${dest}"
  elif [[ "${USE_SYMLINK}" -eq 1 ]]; then
    rm -rf "${dest}"
    ln -s "${SOURCE_DIR}" "${dest}"
    echo "[SYMLINK] ${dest} -> ${SOURCE_DIR}"
  else
    copy_skill_tree "${SOURCE_DIR}" "${dest}"
    echo "[COPIADO] ${dest}"
  fi

  INSTALLED_PATHS+=("${dest}")
done

echo ""
echo "=== Verificando dependencias Python ==="
if [[ "${USE_SYMLINK}" -eq 1 ]]; then
  setup_venv_if_needed "${SOURCE_DIR}"
else
  for dest in "${INSTALLED_PATHS[@]}"; do
    setup_venv_if_needed "${dest}"
  done
fi

echo ""
echo "=== Ejecutando preflight ==="
FIRST_DEST="${INSTALLED_PATHS[0]}"
CHECK_PY="${PYTHON_BIN}"
[[ -x "${FIRST_DEST}/.venv/bin/python" ]] && CHECK_PY="${FIRST_DEST}/.venv/bin/python"

if "${CHECK_PY}" "${FIRST_DEST}/scripts/check_env.py"; then
  echo ""
  echo "Instalación global completada."
  echo "Reinicia tu agente (si ya estaba abierto) y ejecútala desde cualquier carpeta con:"
  echo "  /${SKILL_NAME} /ruta/a/tu/carpeta-de-musica"
else
  echo ""
  echo "La skill se instaló en: ${INSTALLED_PATHS[*]}"
  echo "Completa las dependencias faltantes indicadas arriba antes de ejecutarla."
  exit 1
fi
