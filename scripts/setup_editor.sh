#!/usr/bin/env bash
# Prepara la máquina para editar videos (FFmpeg, dependencias, modelo de ruido, modelo de transcripción, base local).
# Es idempotente: si todo ya está listo termina en segundos. Se ejecuta solo al abrir una sesión en la nube
# (.claude/hooks/session-start.sh) y también a mano:
#   bash scripts/setup_editor.sh [--quiet] [--skip-whisper]
# Nada de esto se sube a GitHub: los modelos quedan en models/ (ignorado por git) y en la caché de Hugging Face.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
QUIET=0
WHISPER=1
for arg in "$@"; do
  case "$arg" in
    --quiet) QUIET=1 ;;
    --skip-whisper) WHISPER=0 ;;
  esac
done
say() { [ "$QUIET" = 1 ] || echo "▸ $*"; }
warn() { echo "⚠ $*" >&2; }
T0=$(date +%s)
step() { STEP_T=$(date +%s); say "$1"; }
done_step() { say "  listo en $(( $(date +%s) - STEP_T )) s"; }

PY="${PYTHON:-python3}"
SUDO=""
[ "$(id -u)" != "0" ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"

# 1. Programas del sistema: solo se instala lo que falta
step "Programas del sistema (ffmpeg, fuentes)"
need_apt=""
command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1 || need_apt="$need_apt ffmpeg"
fc-list 2>/dev/null | grep -qi "dejavu sans" || need_apt="$need_apt fonts-dejavu-core"
if [ -n "$need_apt" ]; then
  if command -v apt-get >/dev/null 2>&1; then
    $SUDO apt-get update -qq >/dev/null 2>&1 || warn "apt-get update falló"
    # shellcheck disable=SC2086
    DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq $need_apt >/dev/null 2>&1 \
      || warn "No se pudo instalar:$need_apt (instálalos a mano)"
  else
    warn "Faltan:$need_apt y no hay apt-get"
  fi
fi
done_step

# 2. Dependencias de Python (se omite si requirements no cambió desde la última instalación correcta)
step "Dependencias de Python"
purelib="$("$PY" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
hashes="$purelib/.videobrain-setup.sha256"
if ! sha256sum --check --status "$hashes" 2>/dev/null; then
  rm -f "$hashes"
  "$PY" -m pip install -q -r requirements-worker.txt || { warn "pip install falló"; exit 1; }
  sha256sum requirements.txt requirements-worker.txt scripts/setup_editor.sh > "$hashes" || rm -f "$hashes"
fi
done_step

# 3. Modelo de reducción de ruido para voz (RNNoise, ~300 KB). Sin él se usa solo el filtro FFT (menos eficaz).
step "Modelo de limpieza de ruido (RNNoise)"
RNN="models/rnnoise-sh.rnnn"
RNN_SHA="70bb6685eb0c2a1d18e2918dca3fbfbd39317010b1802eb1b6ea73a92f3fdec0"
RNN_URL="https://raw.githubusercontent.com/GregorR/rnnoise-models/master/somnolent-hogwash-2018-09-01/sh.rnnn"
if ! echo "$RNN_SHA  $RNN" | sha256sum --check --status 2>/dev/null; then
  mkdir -p models
  rm -f "$RNN"
  for attempt in 1 2 3; do
    if curl -fsSL -m 60 -o "$RNN.tmp" "$RNN_URL" && echo "$RNN_SHA  $RNN.tmp" | sha256sum --check --status; then
      mv "$RNN.tmp" "$RNN"
      break
    fi
    rm -f "$RNN.tmp"
    sleep $((attempt * 2))
  done
  [ -f "$RNN" ] || warn "No se pudo descargar el modelo de ruido; se usará solo afftdn (limpieza más débil)"
fi
done_step

# 4. Modelo de transcripción: se descarga ahora para no esperar en la primera transcripción
if [ "$WHISPER" = 1 ]; then
  step "Modelo de transcripción (Whisper)"
  PYTHONPATH=backend "$PY" - <<'PYCODE' || warn "No se pudo precargar Whisper (se descargará al transcribir)"
import os
from faster_whisper import WhisperModel
name = os.getenv("WHISPER_MODEL", "small")
try:
    WhisperModel(name, device="cpu", compute_type="int8", local_files_only=True)  # ya en caché: instantáneo
except Exception:
    WhisperModel(name, device="cpu", compute_type="int8")  # descarga
PYCODE
  done_step
fi

# 4b. Remotion (gráficos y subtítulos animados): opcional. Sin Node o sin esta instalación se usan los gráficos ASS de siempre.
if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
  step "Remotion (gráficos y subtítulos animados)"
  rhashes="remotion/node_modules/.videobrain-setup.sha256"
  if ! sha256sum --check --status "$rhashes" 2>/dev/null; then
    rm -f "$rhashes"
    if (cd remotion && npm install --no-audit --no-fund --loglevel=error >/dev/null 2>&1); then
      sha256sum remotion/package.json remotion/package-lock.json > "$rhashes" || rm -f "$rhashes"
    else
      warn "npm install en remotion/ falló; se usarán los gráficos ASS (más simples)"
    fi
  fi
  done_step
else
  warn "Node no está instalado: se usarán los gráficos ASS (más simples). Para el estilo animado instala Node 18+."
fi

# 5. Base local de la sesión (SQLite) con las migraciones al día
step "Base de datos local (migraciones)"
PYTHONPATH=backend "$PY" -m alembic upgrade head >/dev/null 2>&1 || warn "alembic upgrade head falló"
done_step

# 6. Verificación final
PYTHONPATH=backend "$PY" -m app.cli doctor
status=$?
say "Preparación terminada en $(( $(date +%s) - T0 )) s"
exit $status
