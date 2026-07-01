import sys,os,pickle,glob; sys.path.insert(0,"/app")
from sap2data import ocr, heuristics as H
def rs(path,i):
    r=pickle.load(open(f"{sys.argv[1]}/{os.path.basename(str(path))}_{i}.pkl","rb")); return (*r[:2],[])
ocr.readScan=rs
from sap2data import parse_documents
for f in sorted(glob.glob("/app/tests/pdfs/*.pdf")):
    b=os.path.basename(f)[:-4]
    for d in parse_documents(f,use_llm=False):
        m=d.metadata
        if H.FOREIGN in m.confidence_notes or m.audit_status=="VALID" or d.document_type=="UNKNOWN": continue
        print("PRIVATE" if b[0].isdigit() else b, d.document_type,m.audit_status,m.extraction_tier[:3],[n.split(":")[0][:60] for n in m.confidence_notes] if b[0].isdigit() else [n[:190] for n in m.confidence_notes if "hard to read" not in n])
