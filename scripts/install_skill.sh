#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: install_skill.sh [--dest DIR]

Install the bundled RSS-Stage1-Audit agent skill into ~/.agents/skills/rss-stage1-audit
(or DIR when --dest is specified).
EOF
}

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
SOURCE_DIR="${REPO_ROOT}/.agents/skills/rss-stage1-audit"
DEST_DIR="${HOME}/.agents/skills/rss-stage1-audit"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dest)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "Error: --dest requires a non-empty directory path." >&2
        exit 1
      fi
      DEST_DIR="$2"
      shift 2
      ;;
    --dest=*)
      DEST_DIR="${1#--dest=}"
      if [[ -z "${DEST_DIR}" ]]; then
        echo "Error: --dest requires a non-empty directory path." >&2
        exit 1
      fi
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

case "${DEST_DIR}" in
  "~") DEST_DIR="${HOME}" ;;
  "~/"*) DEST_DIR="${HOME}/${DEST_DIR#~/}" ;;
esac

if [[ ! -f "${SOURCE_DIR}/SKILL.md" ]]; then
  echo "Error: Skill source not found at ${SOURCE_DIR}/SKILL.md" >&2
  exit 1
fi

if [[ -z "${DEST_DIR}" || "${DEST_DIR}" == "/" ]]; then
  echo "Error: Refusing unsafe destination path: '${DEST_DIR}'" >&2
  exit 1
fi

mkdir -p "${DEST_DIR}"

SRC_REAL="$(cd -- "${SOURCE_DIR}" && pwd -P)"
DST_REAL="$(cd -- "${DEST_DIR}" && pwd -P)"
if [[ "${SRC_REAL}" == "${DST_REAL}" ]]; then
  echo "Skill is already located at ${DST_REAL}"
  exit 0
fi

cp -R "${SOURCE_DIR}/." "${DEST_DIR}/"
echo "Installed rss-stage1-audit skill to ${DST_REAL}"
