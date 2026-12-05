"""Shared vocabulary, currency codes and column headings."""

import re

from ..schemas import UNSURE

CARRY = re.compile(
    r"(?:carried|brought|balance) (?:forward|over)|carry over|a reporter|report$|report (?:de la page|page) precedente"
)
NOTES = re.compile(
    r"\W*(?:(?:requested |scheduled )?delivery|(?:date de )?livraison|tax code|code (?:taxe|tva)|plant|division|batch|lot)\b[^:]*:".replace(
        " ", r"\s*"
    )
)
FOREIGN = (
    f"{UNSURE}: the document does not seem to be in English or French, and other languages are not supported"
)
# Only to notice other languages: German, Spanish, Italian, Dutch, Portuguese
OTHER_WORDS = set(
    "und der die das fur mit von wir sie ihre zum bitte rechnung bestellung datum menge betrag preis summe netto brutto gesamt lieferung kunde seite nummer steuer mwst "
    "el los las por con una del fecha factura pedido cantidad importe precio impuesto iva numero cliente pagina il gli per della fattura ordine quantita importo prezzo totale imposta "
    "het een van voor met uw factuur aantal bedrag prijs btw totaal os uma do da fatura quantidade valor preco imposto".split()
) - {"numero", "total", "per"}
OUR_WORDS = set(
    "the of and for with your our invoice order date quantity amount price total tax number customer page payment delivery supplier vendor item unit net due please bill "
    "le les du des et pour avec votre vos notre nos facture commande quantite montant prix taxe taxes tva numero client paiement livraison fournisseur article unite sur au aux payer".split()
)
OTHER_KIND = "The title says that this is another kind of document"
AMOUNTS = ("net_total", "tax_amount", "gross_total")
# Column headings, written without spaces and punctuation
HEADINGS = {
    "item_no": "slno sino srno item itemno line lineno lineitem no nr pos position posno poste postes ligne lignes noligne #",
    "material": "material materialno materialnumber materialcode sku part partno partnumber article articleno articlenumber itemcode itemnumber productcode productno "
    "product reference referencearticle codearticle codeproduit refarticle refproduit noarticle numeroarticle materiel codemateriel produit",
    "description": "lineitems workperformed workcompleted servicesrendered servicesprovided productname taskdescription jobdescription project projet labour labor itemname name descriptiondesbiensetservices descriptif nature biensetservices servicesrendus servicerendu "
    "marchandise marchandises maindoeuvre mainduvre "
    "intitule objet mission missions task tasks tache taches activity activite job workdone description itemdescription materialdescription productdescription descriptionarticle goodsandservices goods service services shorttext text details particulars "
    "designation designationarticle libelle libellearticle denomination prestation prestations",
    "quantity": "totalhours billablehours days noofdays numberofdays daysworked pcs unitssold quantitysold qtysold quantitysupplied nbr heurestravaillees heuresfacturees totalheures jours nombredejours nbjours nbdejours nbredejours nbrejours duree dureeh temps "
    "count quant q nbdheures nbredheures nombredheures noofunits noofhours numberofunits numberofhours hoursworked nombredunites nbunites nb nbre nombre nombredheures nbheures quantity qty orderqty orderquantity orderedqty quantityordered invoicedqty billedqty units hours quantite qte qtecommandee quantitecommandee qtefacturee quantitefacturee qtelivree quantitelivree heures",
    "unit": "unit uom uo um me unitofmeasure unite unitedemesure uq un",
    "unit_price": "each rateperhour ratehour ratehr hourlyprice dailyrate dayrate rateperday costperhour sellingprice chargeperunit uprice prixhoraire tarif tarifs tarifht tarifunitaire tarifunitaireht tarifjournalier tauxjournalier tauxheure couthoraire tjm "
    "itemprice itemcost unitvalue unitamount montantunitaire montantunitaireht valeurunitaire priceeach priceperhour prixalunite prixparunite prixparheure tarifhoraire tarifhoraireht tauxhoraireht unitprices unitrate hourlyrate tauxhoraire prixuht unitprice priceperunit netprice price unitcost rate costperunit prixunitaire prixunit prixunitht prixunitaireht prixunitairenet pu puht punet prix prixnet coutunitaire",
    "line_total": "fee fees honoraires honorairesht extprice extamount amountcharged prixglobal subtotal soustotal netvalue amount netamount linetotal lineamount total totalamount totalprice totalvalue value extendedprice extension extendedamount montant montantht montantnet montanttotal "
    "grossvalue grossamount primaryvalue valeurbrute montantbrut montantligne valeurnette valeur totalht totalligne prixtotal prixtotalht",
    "other": "hsn hsncode hsnsac hscode codesh codehs taxcode tax vat vatrate taxrate taxamount plant deliverydate delivery codetva codetaxe taxe taxes tva tps tvq gst qst hst division livraison datedelivraison currency devise remarks remarques",
    "discount": "discount discounts disc remise remises rabais escompte",
    "price_per": "per priceper priceunit unitedeprix",
    "reference": "invoicenumber invoiceno invoicenr numerodefacture nofacture facture numerofacture",
    "date": "date",
}
HEADING = {word: name for name, words in HEADINGS.items() for word in words.split()}
NUMERIC = ("quantity", "unit_price", "line_total")
EXTRA = ("price_per", "discount")

CURRENCIES = set(
    "AED ARS AUD BGN BRL CAD CHF CLP CNY COP CZK DKK EUR GBP HKD HUF IDR ILS INR JPY KRW MXN MYR NOK NZD PEN PHP PLN RON RSD RUB SAR SEK SGD THB TRY TWD UAH USD VND ZAR".split()
)
SYMBOLS = {
    "€": "EUR",
    "£": "GBP",
    "$": "USD",
    "US$": "USD",
    "C$": "CAD",
    "CA$": "CAD",
    "A$": "AUD",
    "₹": "INR",
    "¥": "JPY",
    "zł": "PLN",
    "R$": "BRL",
}
MONEY_NAMES = {
    "euro": "EUR",
    "euros": "EUR",
    "usdollar": "USD",
    "usdollars": "USD",
    "canadiandollar": "CAD",
    "poundsterling": "GBP",
    "britishpound": "GBP",
    "canadiandollars": "CAD",
    "dollarcanadien": "CAD",
    "dollarscanadiens": "CAD",
    "dollaramericain": "USD",
    "dollarsamericains": "USD",
    "dollarsus": "USD",
}
MONTHS = {
    name[:n]: number
    for number, names in enumerate(
        [
            "january janvier",
            "february fevrier",
            "march mars",
            "april avril",
            "may mai",
            "june juin",
            "july juillet",
            "august aout",
            "september septembre",
            "october octobre",
            "november novembre",
            "december decembre",
        ],
        1,
    )
    for name in names.split()
    for n in ([3, 4, len(name)] if name not in ("juin", "juillet") else [4, len(name)])
}
