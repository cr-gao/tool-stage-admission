#!/bin/bash
# N x K grid at fixed arrival rate. Usage: grid.sh <family> <scale|-> <rate> <n_requests> <tag> "<N list>" "<K list>"
set -e
FAMILY=$1; SCALE=$2; RATE=$3; NREQ=$4; TAG=$5; NS=$6; KS=$7
ROOT=${FIXTURES:-/root/autodl-tmp/fixtures}
OUT=${RUNS:-/root/autodl-tmp/runs}/$TAG
SCALE_ARG=""; [ "$SCALE" != "-" ] && SCALE_ARG="--scale $SCALE"
for N in $NS; do for K in $KS; do
  echo "=== $TAG family=$FAMILY scale=$SCALE rate=$RATE N=$N K=$K"
  python -m agentserve run --root "$ROOT" --family "$FAMILY" $SCALE_ARG --n-tasks 10 --seed "${SEED:-0}" \
    --n-requests "$NREQ" --rate "$RATE" --n-cap "$N" --k "$K" --out "$OUT/N${N}_K${K}"
done; done
