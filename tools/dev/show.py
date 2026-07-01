import sys,glob; sys.path.insert(0,"/app")
from sap2data import parse_documents
S=sys.argv[1]
for n in sys.argv[2:]:
    f=glob.glob(f"{S}/*/*_{n}.pdf")[0]
    for d in parse_documents(f,use_llm=False):
        m=d.model_dump(); print("==",n,{k:v for k,v in m.items() if k not in("items","metadata")},m["metadata"]["audit_status"],m["metadata"]["confidence_notes"])
        for i in m["items"][:6]: print("    ",{k:v for k,v in i.items() if v is not None})
