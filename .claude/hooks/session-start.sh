#!/bin/bash
# Al abrir una sesión en la nube deja todo listo para editar videos (ver scripts/setup_editor.sh).
set -euo pipefail

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-.}"
bash scripts/setup_editor.sh --quiet

# Variables para toda la sesión: transcripción local y código de la aplicación
if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  {
    echo 'export PYTHONPATH=backend'
    echo 'export TRANSCRIPTION_PROVIDER=faster_whisper'
  } >> "$CLAUDE_ENV_FILE"
fi
