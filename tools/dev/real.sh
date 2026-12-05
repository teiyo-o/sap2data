#!/bin/bash
source "$(dirname "$0")/common.sh"
for n in 0 1 2; do
  dev_python -W ignore -m tests.scoring.eval_holdout --part "$n/3" > "$S/real$n.json" 2> "$S/real$n.err"
done
python3 -I - "$S" <<'P'
import json,sys,collections
t=collections.defaultdict(collections.Counter)
for k in range(3):
    d=json.load(open(f"{sys.argv[1]}/real{k}.json"))
    for key in ("audit_status","english_and_french","tiers","by_type","fields_found"): t[key].update(d[key])
    print({x:d[x] for x in ("files","documents","in_other_languages","seconds","peak_memory_mb")})
for k,v in t.items(): print(k,dict(v))
P
dev_python -m pytest -q -p no:cacheprovider -s tests/test_memory.py | tail -5
