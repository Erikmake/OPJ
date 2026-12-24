#!/usr/bin/env bash
# Descarga (y verifica) el modelo de limpieza de ruido RNNoise en models/. No hace nada si ya está.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
RNN="models/rnnoise-sh.rnnn"
RNN_SHA="70bb6685eb0c2a1d18e2918dca3fbfbd39317010b1802eb1b6ea73a92f3fdec0"
RNN_URL="https://raw.githubusercontent.com/GregorR/rnnoise-models/master/somnolent-hogwash-2018-09-01/sh.rnnn"
ok() { echo "$RNN_SHA  $1" | sha256sum --check --status 2>/dev/null; }
ok "$RNN" && exit 0
mkdir -p models
for attempt in 1 2 3; do
  if curl -fsSL -m 60 -o "$RNN.tmp" "$RNN_URL" && ok "$RNN.tmp"; then
    mv "$RNN.tmp" "$RNN"
    exit 0
  fi
  rm -f "$RNN.tmp"
  sleep $((attempt * 2))
done
exit 1
