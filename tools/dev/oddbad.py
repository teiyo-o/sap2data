import sys,json,glob; sys.path.insert(0,"/app")
from sap2data import parse_many
F="document_number document_type document_date vendor_id currency net_total tax_amount gross_total".split(); X=("description","quantity","unit_price","line_total")
full=0
for f,d in parse_many(sorted(glob.glob(sys.argv[1]+"/odd/*.pdf")),use_llm=False):
    w=json.load(open(str(f)[:-4]+".json")); got=[tuple(getattr(i,x) for x in X) for i in d.items]; want=[tuple(i.get(x) for x in X) for i in w["items"]]
    miss=[k for k in F if w.get(k) is not None and getattr(d,k)!=w[k]]; ok=not miss and got==want; full+=ok
    if got!=want or (d.metadata.audit_status=="VALID" and not ok):
        print(str(f)[-6:-4],d.metadata.audit_status,"missing:",miss); print("  got ",got[:3]); print("  want",want[:3]); print("  notes",[n[:150] for n in d.metadata.confidence_notes])
print("completely right without AI:",full)
