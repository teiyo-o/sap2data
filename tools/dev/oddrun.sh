#!/bin/bash
cd ~/Projects/sap2data; S=$HOME/sap-test-work
for n in 0 1 2; do docker run --rm --network none --memory 2g -v $PWD:/app:ro -v "$PWD/models:/app/models:ro" -v $S:$S:ro --tmpfs /tmp/x --entrypoint python sap2data -W ignore $S/oddscore.py $S $n > $S/odd$n.txt 2>&1 & done; wait
python3 -I - $S <<'P'
import json,sys,collections
t={False:collections.Counter(),True:collections.Counter()}
for k in range(3):
    for l in open(f"{sys.argv[1]}/odd{k}.txt"):
        if l.startswith("{"):
            d=json.loads(l); m=d.pop("llm"); t[m].update(d)
        else: print(l.strip()[:300])
print("without AI",dict(t[False])); print("with AI   ",dict(t[True]))
P
