#!/usr/bin/env bash
# Instala Blender solo cuando un video lo necesita (lo llama `python -m app.cli render3d`; también se puede ejecutar a mano).
# No forma parte de setup_editor.sh a propósito: la mayoría de los videos no usa 3D y así no se alarga el inicio de cada sesión.
set -uo pipefail
command -v blender >/dev/null 2>&1 && exit 0
if ! command -v apt-get >/dev/null 2>&1; then
  echo "Blender no está instalado y no hay apt-get: instálalo desde https://www.blender.org/download/ y deja 'blender' en el PATH" >&2
  exit 1
fi
SUDO=""
[ "$(id -u)" != "0" ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"
install() { DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq --no-install-recommends blender >/dev/null 2>&1; }
# primero con las listas que ya haya; si faltan o están viejas, se actualizan
install || { $SUDO apt-get update -qq >/dev/null 2>&1; install; }
command -v blender >/dev/null 2>&1 || { echo "No se pudo instalar Blender con apt-get" >&2; exit 1; }
