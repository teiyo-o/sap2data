#!/bin/bash
cd ~/Projects/sap2data; S=$HOME/sap-test-work
$S/oddrun.sh
r(){ for n in 0 1 2; do docker run --rm --network none --memory 2g -v "$PWD/models:/app/models:ro" -v "$PWD/tests/pdfs:/app/tests/pdfs:ro" -v $S/rep:/rep --tmpfs /tmp --entrypoint python sap2data -W ignore -m tests.scoring.eval_holdout --part $n/3 --report /rep/$1$n.txt $2 > $S/rep/$1$n.json 2>$S/rep/$1$n.err & done; wait; }
r no --no-llm; r ai
python3 -I - $S/rep <<'P'
import json,sys,collections
def load(k):
    t=collections.defaultdict(collections.Counter); f={}; mem=0; sec=0; other=0
    for n in range(3):
        d=json.load(open(f"{sys.argv[1]}/{k}{n}.json")); mem=max(mem,d["peak_memory_mb"]); sec=max(sec,d["seconds"]); other+=d["in_other_languages"]
        for key in ("audit_status","english_and_french","by_type","fields_found"): t[key].update(d[key])
        for l in open(f"{sys.argv[1]}/{k}{n}.txt"):
            x=json.loads(l); f.setdefault(x["file"],[]).append(x)
    print("==",k,"peak MB",mem,"seconds",sec,"other languages",other); [print("  ",a,dict(b)) for a,b in t.items()]
    return f
a,b=load("no"),load("ai")
print("changed by the AI:")
for k in a:
    for x,y in zip(a[k],b[k]):
        if x!=y: print("  ","PRIVATE" if k[0].isdigit() else k,x["type"],x["status"],x["items"],"->",y["type"],y["status"],y["items"])
P
