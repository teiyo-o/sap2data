import sys,json,random; sys.path.insert(0,"/app")
from pathlib import Path
from tests.generators.generate_synthetic import make
EN=dict(document_number=["Docket","Our sheet","Ticket","Folio","Bill ident"],document_date=["Made out on","Drawn up","Day of writing","Composed"],vendor_id=["Our file with you","Your ledger key","Trader key"],
 gross_total=["Please remit","You owe us","All in","Grand sum owed"],net_total=["Before levies","Pre-duty sum","Bare worth"],tax_amount=["Levies","Duty","State share"],
 description=["What we did","Wares","Job done","Thing sold"],quantity=["How many","Pieces sold","Count"],unit_price=["Each","Apiece","Tariff for one"],line_total=["Extension","Comes to","Row worth"])
FR=dict(document_number=["Folio","Notre feuille","Dossier","Repère"],document_date=["Rédigé le","Fait le","Jour d'écriture"],vendor_id=["Notre dossier chez vous","Votre clé"],
 gross_total=["Vous nous devez","À nous verser","Tout compris"],net_total=["Avant prélèvements","Valeur nue"],tax_amount=["Prélèvements","Part de l'État"],
 description=["Ce que nous avons fait","Chose vendue","Ouvrage"],quantity=["Combien","Pièces vendues"],unit_price=["Chacun","La pièce"],line_total=["Cela fait","Ligne vaut"])
o=Path("tests/output/odd")
for n in range(24):
    r=random.Random(n); lang="en" if n%2 else "fr"; W=EN if lang=="en" else FR
    names=list(W); keep=names if n%3==0 else r.sample(names,5)  # all labels unknown, or half of them
    a=make(o/f"odd_{n:02d}.pdf",700+n,lang=lang,kind="INVOICE",totals="all",rows=r.choice([2,3,5]),show_vendor=True,notes=False,joined_unit=False,rename={k:r.choice(W[k]) for k in keep})
    (o/f"odd_{n:02d}.json").write_text(json.dumps(a,ensure_ascii=False))
