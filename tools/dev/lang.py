import sys,glob,os,pickle,collections; sys.path.insert(0,"/app")
from sap2data import ocr, heuristics as H
def rs(path,i):
    r=pickle.load(open(f"{sys.argv[1]}/{os.path.basename(str(path))}_{i}.pkl","rb")); return (*r[:2],[])
ocr.readScan=rs
from sap2data import parse_documents
c=collections.Counter(); names=collections.defaultdict(list)
for f in sorted(glob.glob("/app/tests/pdfs/*.pdf")):
    b=os.path.basename(f); b="PRIVATE" if b[0].isdigit() else b[:-4]
    try: ds=parse_documents(f,use_llm=False)
    except Exception as e: c["error "+type(e).__name__]+=1; continue
    for d in ds:
        k="other language" if H.FOREIGN in d.metadata.confidence_notes else "en/fr"; c[k,d.document_type,d.metadata.audit_status]+=1; names[k].append(b)
for k,v in sorted(c.items(),key=str): print(k,v)
for k,v in names.items(): print(k,len(v),v)
