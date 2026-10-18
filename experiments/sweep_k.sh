#!/bin/bash
# K sweep at fixed arrival rate and global cap. Usage: sweep_k.sh <family> <scale|-> <rate> <n_cap> <n_requests> <tag> K...
set -e
FAMILY=$1; SCALE=$2; RATE=$3; NCAP=$4; NREQ=$5; TAG=$6; shift 6
ROOT=${FIXTURES:-/root/autodl-tmp/fixtures}
OUT=${RUNS:-/root/autodl-tmp/runs}/$TAG
SCALE_ARG=""; [ "$SCALE" != "-" ] && SCALE_ARG="--scale $SCALE"
for K in "$@"; do
  echo "=== $TAG family=$FAMILY scale=$SCALE rate=$RATE N=$NCAP K=$K"
  python -m agentserve run --root "$ROOT" --family "$FAMILY" $SCALE_ARG --n-tasks 10 \
    --n-requests "$NREQ" --rate "$RATE" --n-cap "$NCAP" --k "$K" --out "$OUT/K$K"
done
