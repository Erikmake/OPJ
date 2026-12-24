#!/usr/bin/env bash
# Instala la voz clonada (Qwen3-TTS, licencia Apache 2.0) en models/. Opcional: ~6 GB de disco y unos minutos.
# Funciona sin tarjeta gráfica y sin enviar audio a ningún servicio. Idempotente.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
REV="fd4b254389122332181a7c3db7f27e918eec64e3"
ENV_DIR="models/voz-env"
MODEL_DIR="models/voz-modelo"
STAMP="$ENV_DIR/.listo"
if [ -f "$STAMP" ] && sha256sum --check --status "$STAMP" 2>/dev/null; then
  exit 0
fi
"${PYTHON:-python3}" -m venv "$ENV_DIR"
"$ENV_DIR/bin/pip" install -q --disable-pip-version-check -r scripts/voz_requirements.txt
"$ENV_DIR/bin/python" -c "
from huggingface_hub import snapshot_download
snapshot_download('Qwen/Qwen3-TTS-12Hz-1.7B-Base', revision='$REV', local_dir='$MODEL_DIR')"
sha256sum scripts/setup_voz.sh scripts/voz_requirements.txt > "$STAMP"
echo "Voz clonada lista"
