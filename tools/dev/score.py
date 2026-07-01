"""score.py FOLDER part parts: compare with the answers. SILENT: called VALID, but something is wrong."""
import json,sys,glob,os,traceback,unicodedata,collections
sys.path.insert(0,"/app")
import sap2data
from sap2data import router
def loose(v): return "".join(x for x in unicodedata.normalize("NFKD",v) if x.isalnum()).lower() if isinstance(v,str) else v
H="document_number document_type document_date vendor_id currency net_total tax_amount other_charges gross_total".split()
files=sorted(glob.glob(sys.argv[1]+"/*.pdf"))[int(sys.argv[2])::int(sys.argv[3])]
llm=len(sys.argv)>4
import pickle
from sap2data import ocr
CACHE=sys.argv[1].rsplit("/",1)[0]+"/cache2"; real=ocr.readScan
def readScan(path,index):
    c=f"{CACHE}/{os.path.basename(os.path.dirname(str(path)))}_{os.path.basename(str(path))}_{index}.pkl"
    if os.path.exists(c): return pickle.load(open(c,"rb"))
    r=real(path,index)
    try: pickle.dump(r,open(c+".tmp","wb")); os.rename(c+".tmp",c)
    except OSError: pass
    return r
ocr.readScan=readScan
def docs(f):
    return [d.model_dump() for d in (router.parse_documents(f,use_llm=llm) if hasattr(router,"parse_documents") else [sap2data.parse_pdf(f,use_llm=llm)])]
for f in files:
    want=json.load(open(f[:-4]+".json")); bad=[]; t=want["trick"]; n=os.path.basename(f)[:-4]
    try: got=docs(f)
    except Exception: print("CRASH",t,n,traceback.format_exc()[-400:].replace("\n"," / ")); continue
    if len(got)!=len(want["documents"]): bad.append(f"documents {len(want['documents'])} -> {len(got)}")
    valid=False
    for w,g in zip(want["documents"],got):
        b=[]
        scan=g["metadata"]["extraction_tier"][0]=="O"
        for k in H:
            if w.get(k)!=g.get(k) and not (scan and isinstance(w.get(k),str) and loose(w[k])==loose(g[k] or "")): b.append(f"{k}: {w.get(k)!r} -> {g.get(k)!r}")
        if len(w["items"])!=len(g["items"]): b.append(f"items {len(w['items'])} -> {len(g['items'])}")
        else:
            for i,(x,y) in enumerate(zip(w["items"],g["items"])):
                for k in x:
                    if x[k]!=y.get(k) and not (isinstance(x[k],str) and loose(x[k])==loose(y.get(k) or "") and (scan or k=="description")): b.append(f"{i}.{k}: {x[k]!r} -> {y.get(k)!r}")
        s=g["metadata"]["audit_status"]
        if s!=w["status"]: b.append(f"status {w['status']} -> {s}")
        if s=="VALID" and b: valid=True
        bad+=b
    print("SILENT" if valid else "WRONG" if bad else "OK",t,n,len(bad),"|","  ".join(bad[:5]))
