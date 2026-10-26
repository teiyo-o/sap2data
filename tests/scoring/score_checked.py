"""How well are real bills read? Compares the program with the results that a person checked and saved on the check page.

    python -m tests.scoring.score_checked BILLS CHECKED [--half fix|test] [--names] [--no-llm] [--dollar CAD|USD]

BILLS is a folder with PDF, JPG or PNG files, CHECKED the folder with the saved JSON files. Prints counts only, no names or values.
--half: the files are split in two halves that never change. Look for mistakes in "fix" only, and keep "test" closed until the end.
--names: also the names of the files and fields that differ. Only for the half "fix".
"""
import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from sap2data import ParseError, dollar, parse_many
from sap2data.cli import KINDS

FIELDS = ("document_number", "document_type", "document_date", "vendor_id", "currency", "net_total", "tax_amount", "other_charges", "gross_total")


def half_of(name):
    """"fix" or "test", always the same for a file name."""
    return "test" if hashlib.sha256(name.encode("utf-8")).digest()[0] % 2 else "fix"


def read_checked(folder):
    """{file name: [document]} of the saved results, in the order of their pages."""
    found = defaultdict(list)
    for path in sorted(Path(folder).glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        found[data["metadata"]["source_file"]].append(data)
    return {name: sorted(documents, key=lambda d: d["metadata"]["first_page"]) for name, documents in found.items()}


def differences(want, got):
    """The names of the fields that differ. Upper and lower case count, spaces do not."""
    def same(a, b):
        if isinstance(a, str) and isinstance(b, str):
            return "".join(a.split()) == "".join(b.split())
        return a == b
    wrong = [name for name in FIELDS if not same(want[name], got[name])]
    if len(want["items"]) != len(got["items"]):
        return [*wrong, "number of items"]
    return wrong + [f"{name} of item {n}" for n, (a, b) in enumerate(zip(want["items"], got["items"]), 1) for name in a if not same(a[name], b[name])]


def score(want, got):
    """(result, differences) of one file: right, right but flagged, flagged, or WRONG BUT VALID."""
    if isinstance(got, ParseError):
        return "not readable", []
    got = [d.model_dump(mode="json") for d in got]
    valid = all(d["metadata"]["audit_status"] == "VALID" for d in got)
    wrong = ["number of documents"] if len(want) != len(got) else [text for a, b in zip(want, got) for text in differences(a, b)]
    if wrong:
        return "WRONG BUT VALID" if valid else "flagged", wrong
    return "right" if valid else "right but flagged", []


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bills")
    parser.add_argument("checked")
    parser.add_argument("--half", choices=("fix", "test"))
    parser.add_argument("--names", action="store_true")
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--dollar", choices=dollar.CHOICES, default=dollar.read(), help="what a lone '$' means, as in sap-parse")
    args = parser.parse_args(argv)
    if args.names and args.half != "fix":
        parser.error("--names needs --half fix, because the other half has to stay closed")
    checked = read_checked(args.checked)
    paths = [p for p in sorted(Path(args.bills).iterdir()) if p.suffix.lower() in KINDS and (not args.half or half_of(p.name) == args.half)]
    known = [p for p in paths if p.name in checked]
    results = defaultdict(list)
    for path, result in parse_many(known, not args.no_llm, args.dollar):
        results[path].append(result)
    counts, fields = Counter(), Counter()
    for path, got in results.items():
        result, wrong = score(checked[path.name], got[0] if isinstance(got[0], ParseError) else got)
        counts[result] += 1
        fields.update({text.split(" of item")[0] for text in wrong})
        if args.names and result != "right":
            print(f"{path.name}: {result} {', '.join(wrong[:12])}")
    print(json.dumps({"bills": len(known), "without a checked result": len(paths) - len(known), "results": dict(counts), "files in which a field differs": dict(fields.most_common())}, indent=2))
    return 1 if counts["WRONG BUT VALID"] else 0


if __name__ == "__main__":
    sys.exit(main())
