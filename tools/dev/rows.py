import sys; sys.path.insert(0,"/app")
from sap2data import router, heuristics as H
for b in sys.argv[2:]:
    p=list(router.readPages(f"{sys.argv[1]}/odd/odd_{b}.pdf")); H.rebuild(p); print("==",b)
    for q in p:
        for r in q.rows: print("  ",[(round(c.x0),c.text[:70]) for c in r.cells])
