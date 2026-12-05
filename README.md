<div align="center">

<img src=".github/logo.svg" width="110" alt="">

# sap2data

**Read an invoice, check the math and save the line items as JSON or YAML.**

![Version](https://img.shields.io/badge/version-v1.0.2-168254)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-25354a)
![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB)
![Docker](https://img.shields.io/badge/Docker-available-2496ED)

[Review page](#review-page) · [Command line](#command-line) · [Install](#install) · [Examples](#examples) · [File formats](#file-formats) · [Automation](#automation)

</div>

An invoice lists four items and a tax amount. The printed total is **$250 too high**.
[sap2data catches the difference](#command-line) and shows you the numbers behind it.

Read English and French invoices, purchase orders, payment advices and stock lists from PDFs, scans or photos. Review the result next to the original in your browser, or process a folder from the command line. Documents stay on your computer.

## Review page

<img src=".github/review.png" alt="The review page with a sample invoice on the left and its five line items, tax and total on the right. The sidebar flags a second invoice whose amounts do not add up.">

[Install sap2data](#install), open a terminal in the project folder and run the same command on Windows, macOS and Linux.

```sh
sap-parse --page
```

The page opens in your browser. If port 8000 is taken, the next free one is used. To run it in Docker instead, see [Docker](#docker).

### Check your first invoice

1. Drop [invoice_en_ruled.pdf](tests/samples/invoice_en_ruled.pdf) and [invoice_math_mismatch.pdf](tests/samples/invoice_math_mismatch.pdf) onto the page.
2. Choose **Next one to check** to jump to the invoice with the discrepancy. Compare each amount with the original. If you correct a field, the totals update immediately.
3. Choose **Save JSON** or **Save YAML**. The page writes to `output/` under the directory where you started it. The saved result records your corrections and the original values.

| On the page | In the saved file | What to check |
| --- | --- | --- |
| Valid | `VALID` | The required fields and applicable arithmetic checks passed. Verify names, dates and identifiers against the original. |
| Needs a look | `INCOMPLETE` | A field is missing or ambiguous. See `metadata.confidence_notes` for the reason. |
| The amounts do not add up | `MATH_MISMATCH` | Compare quantities, prices, discounts, tax and totals. The discrepancy may be on the original itself. |

If a bill only shows **$**, choose CAD or USD at the top of the page. The choice is saved in `settings.json` in the folder where you started the page, or in the project root with Docker. An explicit currency on the document takes precedence.

The page keeps recent documents in a temporary workspace. Save your edits before closing the server. Press **Ctrl+C** in the terminal to stop it, or **Enter** in the Windows Docker launcher.

## Command line

Try the [sample with the incorrect total](tests/samples/invoice_math_mismatch.pdf) from the project folder.

```sh
sap-parse tests/samples/invoice_math_mismatch.pdf --no-llm
```

The command prints JSON. Here are the fields that explain the difference.

```json
{
  "document_number": "RE26/077302",
  "currency": "CAD",
  "net_total": 2236252.14,
  "tax_amount": 424887.91,
  "gross_total": 2661390.05,
  "metadata": {
    "audit_status": "MATH_MISMATCH",
    "confidence_notes": [
      "Items 2236252.14 + tax 424887.91 = 2661140.05, but gross_total is 2661390.05"
    ]
  }
}
```

The four lines plus tax come to **CAD 2,661,140.05**. The invoice says **CAD 2,661,390.05**. The result keeps the printed amount so you can investigate the difference.

To write a file in your current directory, use `--out .` or `-o .`. For example, this creates `invoice_en_ruled.yaml`.

```sh
./sap-parse tests/samples/invoice_en_ruled.pdf --format yaml -o .
```

## Install

### Windows, macOS and Linux

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), a small installer that also brings the right Python. Nothing has to be compiled.

1. Install uv, then open a new terminal.

   | System | Command |
   | --- | --- |
   | Windows | `winget install astral-sh.uv` |
   | macOS and Linux | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

2. Download this project with **Code → Download ZIP** and unpack it, or clone it with Git.
3. Open a terminal in the project folder and install it.

   ```sh
   uv tool install --python 3.12 ".[ai]"
   ```

4. Start the review page.

   ```sh
   sap-parse --page
   ```

If the terminal does not find `sap-parse`, run `uv tool update-shell` and open a new one. To update, download the new version and run step 3 again with `--reinstall`. To remove it, run `uv tool uninstall sap2data`.

`[ai]` adds the package for the optional language model. There is no ready-made one for Macs with an Intel processor, so use `"."` instead of `".[ai]"` there. Windows on ARM is not supported.

### Optional local language model

The parser reads text and runs OCR without a language model. When a label is unfamiliar, the optional model can help identify what it means. The parser takes values from the document and checks the suggested interpretation. The download has 1.1 GB. Run this in the project folder, and on Windows type `curl.exe` instead of `curl`.

```sh
curl -L --create-dirs -o models/qwen2.5-1.5b-instruct-q4_k_m.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
```

sap2data looks for `models/` in the folder where you start it. To start it from anywhere, set `SAP_PARSE_MODEL` to the full path of the file. Use `--no-llm` to skip the model for a run.

### Docker

Docker keeps the program apart from your system and limits it to 2 GB of memory. Start [Docker Desktop](https://www.docker.com/products/docker-desktop/), open a terminal in the project folder and start the review page. The first launch builds the image, which takes several minutes and needs an internet connection.

| System | Command |
| --- | --- |
| Windows | `powershell -ExecutionPolicy Bypass -File tools\start.ps1` |
| macOS and Linux | `./sap-parse --page`, then open [localhost:8000](http://localhost:8000) |

On macOS and Linux, `./sap-parse` also reads files directly. To use Docker yourself, run these commands from the project root in PowerShell, Bash or Zsh.

```sh
docker build -t sap2data .
docker run --rm --network none --memory 2g -v "${PWD}/tests/samples:/files:ro" sap2data /files/invoice_math_mismatch.pdf --no-llm
```

The sample folder is mounted read-only. For your own files, replace `${PWD}/tests/samples` with their folder and change the filename after `/files/`.

## Examples

These commands use the installed CLI. On macOS and Linux, replace `sap-parse` with `./sap-parse` to use Docker from the project folder.

| Task | Command |
| --- | --- |
| Read a French invoice | `sap-parse tests/samples/invoice_fr_labels_above.pdf` |
| Read a scanned page | `sap-parse tests/samples/invoice_scan_skewed.pdf --no-llm` |
| Save a photo as structured data | `sap-parse invoice.jpg -o .` |
| Export a folder as YAML | `sap-parse bills/ -f yaml -o output/` |
| Interpret an ambiguous dollar sign | `sap-parse invoice.pdf --dollar CAD` |
| Leave an ambiguous dollar sign unresolved | `sap-parse invoice.pdf --dollar none` |
| Save files and print the result | `sap-parse bills/ -o output/ --stdout` |
| List all options | `sap-parse --help` |

A PDF containing several documents produces `NAME_1.json`, `NAME_2.json` and so on. On the terminal, a single document from one file prints as an object. Folders and batches print as a list.

## File formats

| Input | How it is read |
| --- | --- |
| PDF with selectable text | Uses word positions, bilingual labels and table headings to find fields and line items. |
| Scanned or mixed PDF | Runs OCR on pages with too little usable text. The review page previews up to 60 pages per file. |
| JPG, JPEG or PNG | Treats each image as one page. Convert HEIC photos to JPEG first. |

JSON and YAML contain the document header, `items` and `metadata`. Missing values appear as `null`. A price per 100 units is recorded in `price_per`, and payment advice lines can include the original invoice number and date.

**What the checks can miss** — A scan can lose part of a description or confuse a letter with a digit while the amounts still balance. A stock list may have no total to check. Review the original before posting a transaction. The [test results](tests/test-results.md) break down performance by layout and image quality.

## Automation

Diagnostics go to standard error. The exit code tells you whether the command processed the files. **Check `metadata.audit_status` separately** before importing a result.

| Exit code | Meaning |
| --- | --- |
| `0` | Processing succeeded, including documents flagged for review |
| `1` | A file failed, an output could not be written or no input files were found |
| `2` | Invalid command-line arguments |

### Python

```python
from sap2data import parse_documents

for document in parse_documents("tests/samples/invoice_math_mismatch.pdf", use_llm=False):
    print(document.document_number, document.metadata.audit_status)
    for note in document.metadata.confidence_notes:
        print(note)
```

Use `parse_pdf()` when you expect exactly one document. For batches, `parse_many()` yields each input path with its result or a `ParseError`.

### Local HTTP service

After building the Docker image, start the API on a free local port. It has no login, so keep it bound to the loopback address.

```sh
docker run --rm --memory 2g -p 127.0.0.1:8001:8000 --entrypoint uvicorn sap2data sap2data.web.api:app --host 0.0.0.0
```

From a second terminal, send a file with `curl`. On Windows use `curl.exe`.

```sh
curl -F file=@tests/samples/invoice_en_ruled.pdf "http://localhost:8001/parse?format=yaml&llm=false"
```

For SQLite, run `python -m tools.json_to_sqlite output/ sap.db` from the project root to import saved JSON files.

## Finding your way around the source

Start with [router.py](src/sap2data/router.py). It reads each page, separates documents and passes them to [the parser](src/sap2data/heuristics/parser.py). The CLI and review page use the same parsing rules.

| Task | Where to look |
| --- | --- |
| Read scans and photos | [ocr.py](src/sap2data/ocr.py) reads the image. [layout.py](src/sap2data/layout.py) groups words into rows and cells. |
| Recognize English and French fields | [labels.py](src/sap2data/labels.py) interprets words. [fields.py](src/sap2data/heuristics/fields.py) finds nearby values. |
| Extract line items | [columns.py](src/sap2data/heuristics/columns.py) locates headings. [tables.py](src/sap2data/heuristics/tables.py) follows items across pages. |
| Check the math | [totals.py](src/sap2data/heuristics/totals.py) selects totals. [schemas.py](src/sap2data/schemas.py) assigns the audit status. |
| Review corrections | [check_page.py](src/sap2data/web/check_page.py) serves the page. [review.py](src/sap2data/review.py) checks edits. |
| Change command-line output | [cli.py](src/sap2data/cli.py) handles options. [exporter.py](src/sap2data/exporter.py) writes JSON and YAML. |

Run `tools/dev/test.sh tests/test_check_page.py` for the review page or `tools/dev/test.sh` for the full suite after building the image. The [development scripts](tools/dev/README.md) default to one CPU per container. Keep private test files in `tests/pdfs/` and generated results in `tests/output/`. Both directories are excluded from Git and Docker builds.

## License

sap2data is free for people, small and medium companies, schools, non-profits and public bodies, also for paid work. Companies whose group earned **more than 10 million US dollars** in the last financial year need a paid license. To get one, open an issue with the title "Commercial license".

If you use sap2data in a website or another online service for others, say so where people can find it, for example "Uses sap2data" with a link to this repository.

The full terms are in [LICENSE.md](LICENSE.md): the Apache License 2.0 with additional terms.

## Model credits

The bundled [PP-OCRv6 small recognition model](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx) and optional [Qwen2.5 1.5B Instruct model](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) are distributed under Apache 2.0. The OpenCV dependency includes FFmpeg libraries under the LGPL.
