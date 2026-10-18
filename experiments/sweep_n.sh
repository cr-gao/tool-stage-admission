#!/bin/bash
# Global-cap sweep at fixed arrival rate with the tool stage effectively unlimited (K = k_max).
# Usage: sweep_n.sh <family> <scale|-> <rate> <k> <n_requests> <tag> N...
set -e
FAMILY=$1; SCALE=$2; RATE=$3; K=$4; NREQ=$5; TAG=$6; shift 6
ROOT=${FIXTURES:-/root/autodl-tmp/fixtures}
OUT=${RUNS:-/root/autodl-tmp/runs}/$TAG
SCALE_ARG=""; [ "$SCALE" != "-" ] && SCALE_ARG="--scale $SCALE"
for N in "$@"; do
  echo "=== $TAG family=$FAMILY scale=$SCALE rate=$RATE N=$N K=$K"
  python -m agentserve run --root "$ROOT" --family "$FAMILY" $SCALE_ARG --n-tasks 10 \
    --n-requests "$NREQ" --rate "$RATE" --n-cap "$N" --k "$K" --out "$OUT/N$N"
done
