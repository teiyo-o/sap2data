# sap2data

Reads SAP invoices, purchase orders, payment advices and stock lists in **English and French**, as PDF, digital or scanned, or as a photo (JPG, PNG), in layouts it has never seen, and returns checked **JSON** or **YAML**.
It says `VALID` only if it can prove it. What it is not sure of stays empty, with a note. There are no templates per company. Everything runs on your own computer, and no bill leaves it.

## Start on Windows

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it once.
2. Download this project ("Code", then "Download ZIP") and unpack it.
3. Run `./tools/start.ps1` in PowerShell from the project folder.
4. The page opens in the browser. Drop in your bills.

On Linux or a Mac, `./sap-parse --page` does the same.

## The check page

Every bill stands next to its original. What the program is not sure of is marked. Type the right value, tick what you have compared, and save as JSON or YAML in the folder `output`.

- **The math decides here, too.** After every change the amounts are checked again. Nobody can tick away amounts that do not add up.
- The saved file says what a person changed and what was there before.
- A number that can mean two things, such as "1,234", is refused: write 1234.00 or 1.2340.
- A result never replaces a file that comes from another bill.
- **A lone "$"**: choose once at the top whether it means CAD or USD. The choice is kept for the next time and also changes the bills that are open, but not what you typed or files that are already saved.
- The page has no login and can only be opened on this computer. Bills are kept until the page is turned off, or until about 200 MB of newer ones have come in.

## Command line

```bash
./sap-parse invoice.pdf                                # JSON on the screen
./sap-parse invoice.pdf --format yaml --out output/    # writes output/invoice.yaml
./sap-parse photo.jpg                                  # a photo or a screenshot of one page
./sap-parse folder/ --out output/                      # a whole folder, one file per document
./sap-parse folder/ --out output/ --no-llm             # faster, without the language model
./sap-parse folder/ --out output/ --dollar CAD         # what a lone "$" means: CAD, USD or none. Without it, the choice of the check page counts
```

`./sap-parse` runs the program in Docker, without network, and builds the image the first time (some minutes). Messages go to stderr, the result to stdout or to files.
A PDF that holds several documents gives `NAME_1.json`, `NAME_2.json` and so on, or a list on the screen. A second copy of the same page is left out.
The exit code is 0, 1 if a file could not be read, or 2 for a wrong option.

## The language model

Tier 3 needs a model file, which is not part of this repository (1.1 GB, Apache-2.0). Without it, the rules still work and a note says that Tier 3 was skipped.

```bash
curl -L --create-dirs -o models/qwen2.5-1.5b-instruct-q4_k_m.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
```

`SAP_PARSE_MODEL` can point to another `.gguf` file.

## How it works

| Tier | When | What |
|---|---|---|
| 1 `VECTOR_HEURISTIC` | always | Reads the text with its positions. Finds labels by meaning (English and French, also both at once, such as "Quantité / Quantity") and takes the value beside or below. Finds the table by its headings, or by quantity × price = total |
| 2 `OCR_HEURISTIC` | a page has under 20 characters of text | Makes a picture of that page only, reads every line twice with OCR (also French accents), looks up to three more times at words that the two readings do not agree on, and then the same as Tier 1. These looks can only confirm a word, never change it. Photos (JPG, PNG) are turned upright and cut down to the part with text first |
| 3 `TINY_LLM_FALLBACK` | the result is not `VALID` | A small language model says what the labels mean that the rules do not know. If there are none, it is not even loaded |

Only labels are translated, never values: names, numbers and descriptions stay exactly as they are printed.

The language model **cannot make up a value**: it only says what a printed label or heading means, or chooses between printed texts. The program
uses an answer only if something else confirms it: amounts must fit together, and for a number or a date the model must give the same answer three times,
to questions asked in different ways. Otherwise the field stays `null`. No math can prove a number, a date or a type, so a document is never `VALID` if only the model says what they are. `confidence_notes` lists every field it filled, and every answer that was refused.

## Result

```yaml
document_number: RE26/090633
document_type: INVOICE          # INVOICE, PURCHASE_ORDER, PAYMENT_ADVICE, STOCK_LIST or UNKNOWN
document_date: '2026-01-20'
vendor_id: V-71125
currency: GBP
net_total: 2443315.73
tax_amount: 464229.99
other_charges: null             # shipping, discounts and rounding below the table, together
gross_total: 2907545.72
items:
- item_no: '1'
  material: null
  description: Safety valve
  quantity: 1143.0
  unit: M
  unit_price: 759.11
  price_per: null               # 100, if the price is for 100 pieces
  discount_percent: null
  discount: null
  line_total: 867662.73
  reference: null               # on a payment advice: the invoice that is paid, and its date
  reference_date: null
# ... 4 more items
metadata:
  source_file: invoice_en_ruled.pdf
  pages: 1
  first_page: 1
  extraction_tier: VECTOR_HEURISTIC
  audit_status: VALID
  confidence_notes: []
```

What is not in the document is `null`. **Always look at `audit_status`:**

| audit_status | Meaning |
|---|---|
| `VALID` | `quantity` × `unit_price` = `line_total` in every line that prints them, the sum of `line_total` + `tax_amount` + `other_charges` = `gross_total` within 0.02, number, date, type and currency were found, and nothing was unclear |
| `MATH_MISMATCH` | The amounts do not add up: something was misread, or the document itself is wrong. A person should look |
| `INCOMPLETE` | Something is missing. `confidence_notes` says what |

If no gross total is printed, as on many purchase orders, the items are compared with `net_total`, and a note says so.

These things are never guessed. The field stays `null`, or a note says "Not certain", and the document is not `VALID`:

- **A date such as 05/06/2026**, if neither another date nor the country tells which part is the month.
- **An amount with only "$"**, if no tax (TPS, TVQ, HST, QST) and no address in Canada or the USA tells which dollar it is. A delivery to Canada proves nothing, because foreign shops deliver there too.
  You can choose CAD or USD once, on the check page or with `--dollar`. Then such a bill can be `VALID`, and a note says that the dollar comes from your choice. What the bill itself says always counts more, and the "$" stays unclear if the bill names something that speaks against your choice, such as Canada and you chose USD.
- **An item without a name**, or a text that could belong to two items.
- **A printed label** of the vendor number, the net total or the gross total without a value that belongs to it.
- **Two totals** that differ by less than 1.00, such as before and after rounding, if the labels do not tell which one counts.
- **A column with an unknown heading** that could be the unit, the quantity or another field, and two quantities that both fit the price.
- **A text on a scan** that OCR read in two different ways.
- **Another language** than English or French.

`VALID` proves the amounts. For names, numbers and dates, it means that nothing spoke against them. On a scan, look at those too, because OCR can make the same mistake twice.
A stock list has no total to compare with, so its `VALID` only means that nothing is missing.

## In other programs

```python
from sap2data import parse_documents, parse_pdf   # after: pip install .   (Python 3.11 or 3.12)
document = parse_pdf("invoice.pdf")                     # a pydantic model. An error if the file holds several documents
documents = parse_documents("scans.pdf")                # a list
documents = parse_documents("scans.pdf", dollar="CAD")  # what a lone "$" means, if nothing on the bill tells

from sap2data.review import review                      # the corrections of a person, checked again
document = review(document, {"gross_total": "2 661 140,05"})
```

```bash
# Web service (UiPath, n8n, webhooks): POST a PDF, JPG or PNG to http://localhost:8000/parse. It has no login, so keep it on this computer
docker run --rm -p 127.0.0.1:8000:8000 --memory 2g -v "$PWD/models:/app/models:ro" --entrypoint uvicorn sap2data sap2data.web.api:app --host 0.0.0.0
curl -F file=@invoice.pdf "http://localhost:8000/parse?format=yaml&dollar=CAD"

# JSON results into a database
python -m tools.json_to_sqlite output/ sap.db
```

## Tests and the blind test

The rules were made with made-up documents only, with known answers: `tests/samples/` and `tests/generators/generate_synthetic.py` for usual layouts, and
`tests/generators/generate_hard.py` for more than 100 difficult tricks, such as two-line headings, prices per 100, no headings, copies, rotated pages or misleading names.
`tests/generators/generate_pictures.py` makes bills that are only a picture, with a table of taxes or with several discounts per line, and photos of bills that lie on a table.
`tests/generators/generate_templates.py` makes bills in 18 layouts, such as those that people download as a template, and `tests/generators/generate_any.py` puts a new layout together at random for every bill. To make new ones:

```bash
mkdir -p hard && docker run --rm --user "$(id -u)" -v "$PWD/hard:/out" --entrypoint python sap2data -m tests.generators.generate_hard /out --first 1 --count 50 --mix 4
```

To score the program on your own bills, check them on the page, save them as JSON, and compare. It prints counts only:

```bash
docker run --rm --network none --memory 2g -v "$PWD/bills:/bills:ro" -v "$PWD/output:/checked:ro" -v "$PWD/models:/app/models:ro" --entrypoint python sap2data -m tests.scoring.score_checked /bills /checked
```

`tests/pdfs/` holds real documents. It is not in git, not in the image and not used by any test.

```bash
docker run --rm --memory 2g -v "$PWD/models:/app/models:ro" -v "$PWD/.gitignore:/app/.gitignore:ro" --tmpfs /tmp --entrypoint python sap2data -m pytest -q -p no:cacheprovider
docker run --rm --memory 2g -v "$PWD/models:/app/models:ro" -v "$PWD/tests/pdfs:/app/tests/pdfs:ro" --entrypoint python sap2data -m tests.scoring.eval_holdout
```

The first time that new made-up PDFs were read (rules only): of 3,840 digital ones with 2 to 5 tricks each, 3,825 were exactly right, 12 were not `VALID`, 2 were `VALID` with
a wrong text, and 1 had a mistake in its own answers. Of 120 scans with 2 tricks each, 95 were right, 21 were not `VALID`, and 4 were `VALID` with something wrong or missing.
Of 1,920 later ones with 3 or 4 tricks each, also from small shops, 1,916 were right, 2 were not `VALID`, and 2 were `VALID` with a wrong text.
Of 3,600 more with 4 tricks each, 3,588 were right, 8 were not `VALID`, 3 were `VALID` with something wrong or missing, and 1 could not be read.
With today's OCR model, four times 200 new scans (half French, half English; clean, crooked, faded, blurred or photographed): 690 of 800 were right, 105 were not `VALID`, and 5 were `VALID`
with something wrong or missing (2, 2, 1 and 0 in the four batches, because the causes were fixed after each). Of 120 new bills that are only a picture, 110 were right and 10 were not `VALID`.
Since photos can be opened directly, all of them read for the first time:

| New made-up documents | Number | Right | Not `VALID` | `VALID` with something wrong or missing |
|---|---|---|---|---|
| Digital PDFs with 4 tricks | 1,200 | 1,194 | 5 | 1 |
| Scans with 200 DPI | 400 | 341 | 55 | 4 |
| Scans with 400 DPI | 220 | 192 | 24 | 4 |
| Photos of a phone | 234 | 219 | 15 | 0 |
| Small photos, 1,600 pixels | 234 | 198 | 35 | 1 |

The causes of the wrong ones are fixed, but the next new PDFs can bring others, and so can real documents.

Then came layouts instead of tricks. First four that people download as a template and fill in, with six sets of words. A set was read for the first time only after the sets before it were fixed:

| Words of the four templates, digital | Number | Right | Not `VALID` | `VALID` with something wrong or missing | After fixing the causes: right / not `VALID` / wrong |
|---|---|---|---|---|---|
| Second set | 400 | 288 | 80 | 32 | 400 / 0 / 0 |
| Third set, unusual words | 400 | 170 | 192 | 38 | 394 / 6 / 0 |
| Fourth set, unusual words | 400 | 196 | 190 | 14 | 373 / 27 / 0 |
| Fifth set, words from template websites | 400 | 331 | 30 | 39 | 400 / 0 / 0 |
| Sixth set, words from other websites | 400 | 229 | 170 | 1 | 400 / 0 / 0 |

Fourteen more layouts, each read for the first time before anything was fixed for it: of 1,620 digital bills, 1,065 were right, 304 were not `VALID`, and 251 were `VALID` with something wrong or missing, nearly all in three layouts (two tables, sections with titles, two pages). After fixing the causes, 980 bills of these layouts were all right.

At last, layouts put together at random, so that no two bills look the same. The harder half has the tax inside of the prices, totals side by side, only names and amounts, or headings on two lines. This is the best guess of how the program does on a layout that it has never seen:

| Layouts at random, read for the first time, in this order | Number | Right | Not `VALID` | `VALID` with something wrong or missing |
|---|---|---|---|---|
| Digital | 1,000 | 893 | 90 | 17 |
| Digital, after fixing those | 1,000 | 902 | 98 | 0 |
| Digital, harder | 1,000 | 854 | 117 | 29 |
| Digital, harder, after fixing those | 1,500 | 1,340 | 160 | 0 |
| Scans and photos | 180 | 125 | 50 | 5 |
| Scans and photos, harder, eight batches, causes fixed after each | 3,000 | 2,098 | 871 | 31 |
| The last of these batches alone | 780 | 542 | 232 | 6 |

Most of the digital ones that are not `VALID` have only a "Reference no.", which the program does not take for the number of the bill.
So of new scans and photos, about 7 in 10 are right, nearly 3 in 10 ask for a look, and about 1 in 100 is `VALID` with a mistake. Mostly it is in the name of an item, such as a missing line or letter. Three times in the last batch it was one unit price, and once a net total was left out; the causes of those are fixed. **Compare every bill with its original before you book it**, above all scans.
All of these are made-up bills. How the program does on real ones of your own is not known: `score_checked` tells.

`eval_holdout` prints totals only, no names. If you fix a rule because of a file in `tests/pdfs/`, that file is no longer a blind test. This has happened to the first 62 files: they were opened to find
out what goes wrong, so an honest score needs new ones.

Peak memory, measured by `tests/test_memory.py`: 73 MB for digital PDFs, 395 MB for scans, 1,342 MB with the language model. A photo takes 2 to 4 seconds on a computer with 12 processors that has nothing else to do, and about 11 if the language model is asked, too.

## Limits

- Labels in words that the program does not know are the most frequent reason for `INCOMPLETE` or `MATH_MISMATCH`.
- A bill whose only number is called "Reference no." is `INCOMPLETE`, because that can also be the number of an order or a customer.
- If the prices already include the tax, `tax_amount` is filled in, `net_total` stays `null`, and a note says so.
- A picture with less than 900 pixels on its long side can hardly be read, and the result says so.
- Other kinds of documents, such as delivery notes, credit memos, pay slips or time sheets, come out as `UNKNOWN` and are never `VALID`.
- Scans are read less well than digital PDFs, above all blurred ones: spaces, "O" and "0", "œ", or a lone digit are sometimes lost. What is visibly missing
  or unsure gives `INCOMPLETE` with a note "Not readable on the scan".
- A picture file is one page. Several photos of one bill are not put together. HEIC, the usual format of an iPhone, is not supported: save it as JPG first.
- Small photos, such as those that a messenger has made smaller, are read less well than the original ones.
- On a scan, a line of text that OCR does not see at all leaves no trace. If it is the last line of a long item name, the name is too short and the document can still be `VALID`. Pale small print is looked for twice, but can still be missed.
- A stock list on a scan is always `INCOMPLETE`, because it has no total that could prove the numbers.
- Languages: English and French, with the words used in Canada, too. Documents in other languages are never `VALID`.

## Licenses

The model that reads letters on scans, `src/sap2data/ocr_model/PP-OCRv6_small_rec.onnx`, is [PP-OCRv6 small](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx) of PaddlePaddle (Apache-2.0).
The packages have permissive licenses (MIT, BSD, Apache-2.0, Pillow's own). PyMuPDF is not used. One thing for a strict company
list: the OpenCV package, which RapidOCR needs, contains FFmpeg libraries under the LGPL.
