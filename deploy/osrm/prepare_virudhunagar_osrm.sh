#!/usr/bin/env bash
# LogiFlows — Prepare Self-Hosted Virudhunagar OSRM Road Graph Data
set -euo pipefail

DATA_DIR="${1:-deploy/osrm/data}"
PBF_URL="${PBF_URL:-https://download.geofabrik.de/asia/india/southern-zone-latest.osm.pbf}"
PBF_FILE="${PBF_FILE:-southern-zone-latest.osm.pbf}"
OUTPUT_PREFIX="${OUTPUT_PREFIX:-virudhunagar-latest}"

mkdir -p "$DATA_DIR"
ABS_DIR="$(cd "$DATA_DIR" && pwd)"

if [[ ! -f "$ABS_DIR/$PBF_FILE" ]]; then
  echo "[OSRM] Downloading OSM PBF extract from $PBF_URL..."
  curl -fL "$PBF_URL" -o "$ABS_DIR/$PBF_FILE"
fi

echo "[OSRM] Running osrm-extract..."
docker run --rm -t -v "$ABS_DIR:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 \
  osrm-extract -p /opt/car.lua "/data/$PBF_FILE"

BASE_NAME="${PBF_FILE%.osm.pbf}"
echo "[OSRM] Running osrm-partition..."
docker run --rm -t -v "$ABS_DIR:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 \
  osrm-partition "/data/${BASE_NAME}.osrm"

echo "[OSRM] Running osrm-customize..."
docker run --rm -t -v "$ABS_DIR:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 \
  osrm-customize "/data/${BASE_NAME}.osrm"

if [[ "$BASE_NAME" != "$OUTPUT_PREFIX" ]]; then
  for f in "$ABS_DIR/${BASE_NAME}".osrm*; do
    suffix="${f#$ABS_DIR/$BASE_NAME}"
    cp -f "$f" "$ABS_DIR/${OUTPUT_PREFIX}${suffix}"
  done
fi

echo "[OSRM] Graph prepared at $ABS_DIR/${OUTPUT_PREFIX}.osrm"
