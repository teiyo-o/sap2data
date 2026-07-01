import sys,json,glob; sys.path.insert(0,"/app")
from sap2data import parse_many
S=sys.argv[1]; part=int(sys.argv[2]); F="document_number document_type document_date vendor_id currency net_total tax_amount gross_total".split()
files=sorted(glob.glob(S+"/odd/*.pdf"))[part::3]
for llm in (False,True):
    t=dict(right=0,wrong=0,empty=0,items_right=0,items_all=0,valid=0,valid_wrong=0); bad=[]
    for f,d in parse_many(files,use_llm=llm):
        w=json.load(open(str(f)[:-4]+".json")); miss=0
        for k in F:
            g=getattr(d,k); 
            if w.get(k) is None: continue
            s="empty" if g in (None,"UNKNOWN") else "right" if g==w[k] else "wrong"; t[s]+=1
            if s=="wrong": bad.append((str(f)[-6:-4],k,w[k],g)); miss=1
        key=lambda i:tuple((i.get(x) if isinstance(i,dict) else getattr(i,x)) for x in ("description","quantity","unit_price","line_total"))
        got=[key(i) for i in d.items]; want=[key(i) for i in w["items"]]; t["items_all"]+=len(want); t["items_right"]+=sum(x in got for x in want)
        v=d.metadata.audit_status=="VALID"; t["valid"]+=v; t["valid_wrong"]+=v and bool(miss or sorted(map(str,got))!=sorted(map(str,want)))
    print(json.dumps(dict(llm=llm,**t))); print(" ",bad[:6])
