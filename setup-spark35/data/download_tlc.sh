#!/usr/bin/env bash
# Download NYC TLC trip data_stream (plan §3) from the official CloudFront host.
# Usage: ./download_tlc.sh <dest_dir> [types] [first_year] [last_year]
#   types: comma list of yellow,green,fhv,fhvhv (default: yellow)
#   e.g.   ./download_tlc.sh ./raw/tlc yellow,fhvhv 2019 2025
# Then upload once to your bucket:  aws s3 sync ./raw/tlc s3://<bucket>/raw/tlc/   (or `mc mirror` for MinIO)
set -euo pipefail
DEST=${1:?dest dir}; TYPES=${2:-yellow}; FIRST=${3:-2023}; LAST=${4:-2024}
BASE=https://d37ci6vzurychx.cloudfront.net/trip-data
mkdir -p "$DEST/zones"
curl -fsSL -o "$DEST/zones/taxi_zone_lookup.csv" https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv
IFS=, read -ra TS <<< "$TYPES"
for t in "${TS[@]}"; do
  mkdir -p "$DEST/$t"
  for y in $(seq "$FIRST" "$LAST"); do
    for m in $(seq -w 1 12); do
      f="${t}_tripdata_${y}-${m}.parquet"
      [[ -s "$DEST/$t/$f" ]] && continue
      if curl -fsSL --retry 3 -o "$DEST/$t/$f.part" "$BASE/$f"; then
        mv "$DEST/$t/$f.part" "$DEST/$t/$f"; echo "ok   $f"
      else
        rm -f "$DEST/$t/$f.part"; echo "skip $f (not published)"
      fi
    done
  done
done
du -sh "$DEST"/*
