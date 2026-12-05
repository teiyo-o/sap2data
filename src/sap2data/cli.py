"""sap-parse: read SAP documents in PDF, JPG or PNG, and print or save JSON or YAML."""

import argparse
import sys
from itertools import groupby
from pathlib import Path

from . import dollar, exporter
from .router import ParseError, parse_many

KINDS = (".pdf", ".jpg", ".jpeg", ".png")

def findFiles(inputs):
    """Every PDF and picture of the given files and folders, in order."""
    for given in map(Path, inputs):
        if given.is_dir():
            found = sorted(p for p in given.iterdir() if p.suffix.lower() in KINDS and p.is_file())
            if not found:
                print(f"{given}: no PDF, JPG or PNG in this folder", file=sys.stderr)

            yield from found
        else:
            yield given

def _parseArgs(argv):
    parser = argparse.ArgumentParser(
        prog="sap-parse",
        description="Read SAP invoices, purchase orders, payment advices and stock lists in PDF, digital or scanned, or as a photo (JPG, PNG), and return JSON or YAML.",
    )

    parser.add_argument("inputs", nargs="*", metavar="PATH", help="PDF, JPG or PNG files, or folders with them")
    parser.add_argument(
        "--page", nargs="?", type=int, const=8000, metavar="PORT",
        help="open the review page in the browser, instead of reading files here. Results are saved in the folder output/",
    )
    parser.add_argument("-f", "--format", choices=exporter.FORMATS, default="json")
    parser.add_argument(
        "-o", "--out", metavar="FOLDER",
        help="write one file per document there: NAME.json, or NAME_1.json, NAME_2.json for a PDF with several documents",
    )
    parser.add_argument("--stdout", action="store_true", help="print the result (the default without --out)")
    parser.add_argument("--no-llm", action="store_true", help="never use the language model (Tier 3)")
    parser.add_argument(
        "--dollar",
        choices=(*dollar.CHOICES, "none"),
        help="what a lone '$' means if the document does not tell (default: the choice of the check page. Without one, or with none, the currency stays empty)",
    )

    args = parser.parse_args(argv)
    if args.page is None and not args.inputs:
        parser.error("give a file or a folder, or --page to open the review page")
    if args.page is not None and args.inputs:
        parser.error("--page takes no files. Drop them onto the page")

    return args

def _outputNames(paths):
    """Disambiguate files with the same stem from different input folders."""
    names = {}
    for path in paths:
        name, n = path.stem, 2
        while name in names.values():
            name, n = f"{path.stem}_{n}", n + 1

        names[path] = name

    return names

def main(argv=None):
    args = _parseArgs(argv)
    if args.page is not None:
        from .web.launch import openPage

        return openPage(args.page)

    paths = list(dict.fromkeys(findFiles(args.inputs)))
    names = _outputNames(paths)
    single = len(args.inputs) == 1 and not Path(args.inputs[0]).is_dir()

    currency = args.dollar
    if currency is None:
        currency = dollar.read()
    elif currency == "none":
        currency = None

    results = {}
    failed = 0

    parsed = parse_many(paths, not args.no_llm, currency)
    for path, group in groupby(parsed, key=lambda pair: pair[0]):
        documents = [result for _, result in group]
        try:
            for number, document in enumerate(documents, 1):
                if isinstance(document, ParseError):
                    raise document

                state = (f"{document.metadata.extraction_tier}, {document.metadata.audit_status}, "
                         f"{len(document.items)} items")
                if args.out:
                    name = names[path] if len(documents) == 1 else f"{names[path]}_{number}"
                    state += f" -> {exporter.write(document, args.out, args.format, name)}"

                if args.stdout or not args.out:
                    results.setdefault(path, []).append(document)

                print(f"{path.name}: {state}", file=sys.stderr)
        except (ParseError, OSError) as e:
            failed += 1
            print(f"error: {e}", file=sys.stderr)

    if results:
        printed = [document for path in paths for document in results.get(path, [])]
        exporter.toStdout(printed[0] if single and len(printed) == 1 else printed, args.format)

    return 1 if failed or not paths else 0

if __name__ == "__main__":
    sys.exit(main())
