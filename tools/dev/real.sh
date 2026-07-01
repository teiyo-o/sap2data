#!/bin/bash
cd ~/Projects/sap2data; S=$HOME/sap-test-work
for n in 0 1 2; do docker run --rm --network none --memory 2g -v "$PWD/models:/app/models:ro" -v "$PWD/tests/pdfs:/app/tests/pdfs:ro" --tmpfs /tmp --entrypoint python sap2data -W ignore -m tests.scoring.eval_holdout --part $n/3 > $S/real$n.json 2>$S/real$n.err & done; wait
python3 -I - $S <<'P'
import json,sys,collections
t=collections.defaultdict(collections.Counter)
for k in range(3):
    d=json.load(open(f"{sys.argv[1]}/real{k}.json"))
    for key in ("audit_status","english_and_french","tiers","by_type","fields_found"): t[key].update(d[key])
    print({x:d[x] for x in ("files","documents","in_other_languages","seconds","peak_memory_mb")})
for k,v in t.items(): print(k,dict(v))
P
docker run --rm --memory 2g --network none -v "$PWD/models:/app/models:ro" --tmpfs /tmp --entrypoint python sap2data -m pytest -q -p no:cacheprovider -s tests/test_memory.py | tail -5
