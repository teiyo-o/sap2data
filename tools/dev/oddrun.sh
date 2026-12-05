#!/bin/bash
source "$(dirname "$0")/common.sh"
mkdir -p "$S/odd"
dev_python tools/dev/odd.py
for n in 0 1 2; do
  dev_python -W ignore tools/dev/oddscore.py tests/output "$n" > "$S/odd$n.txt" 2>&1
done
python3 -I - "$S" <<'P'
import json,sys,collections
t={False:collections.Counter(),True:collections.Counter()}
for k in range(3):
    for l in open(f"{sys.argv[1]}/odd{k}.txt"):
        if l.startswith("{"):
            d=json.loads(l); m=d.pop("llm"); t[m].update(d)
        else: print(l.strip()[:300])
print("without AI",dict(t[False])); print("with AI   ",dict(t[True]))
P
