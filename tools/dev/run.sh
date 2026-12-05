#!/bin/bash
source "$(dirname "$0")/common.sh"
for s in "$@"; do
  echo "== $s"
  tools/dev/score.sh "$s" | cut -c1-300
done
