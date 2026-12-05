"""Blind test on the real PDFs in tests/pdfs/: how many come out well, through which tier, and with how much memory.

    python -m tests.scoring.eval_holdout [FOLDER] [--answers FOLDER] [--report FILE] [--no-llm]

Only totals are printed, no names and no contents. --report writes one line per file, for your own eyes. --answers compares
with your own checked results, NAME.json in the output format. Never change a rule because of a file in here: the numbers
would stop telling how well new layouts are read.
"""
import argparse
import json
import resource
import time
from collections import Counter
from itertools import groupby
from pathlib import Path

from sap2data import ParseError, heuristics, parse_many

HEADER = ("document_number", "document_type", "document_date", "vendor_id", "currency", "net_total", "tax_amount", "other_charges", "gross_total")


def compare(document, answer):
    """(right, asked) for header fields and for items."""
    header = [getattr(document, n) == answer.get(n) for n in HEADER if answer.get(n) is not None]
    wanted = [(i.get("quantity"), i.get("unit_price"), i.get("line_total")) for i in answer.get("items", [])]
    got = Counter((i.quantity, i.unit_price, i.line_total) for i in document.items)
    return sum(header), len(header), sum((got & Counter(wanted)).values()), len(wanted)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", nargs="?", type=Path, default=Path("tests/pdfs"))
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--part", default="0/1", help="for example 1/4: only the second of four parts")
    args = parser.parse_args()
    part, parts = map(int, args.part.split("/"))
    files = sorted(p for p in args.folder.iterdir() if p.suffix.lower() == ".pdf")[part::parts]
    status, tiers, kinds, filled, missing, lines, score = Counter(), Counter(), Counter(), Counter(), Counter(), [], [0, 0, 0, 0]
    ours, other = Counter(), 0
    start = time.time()
    documents = ((path, n, result) for path, group in groupby(parse_many(files, use_llm=not args.no_llm), key=lambda pair: pair[0]) for n, (_, result) in enumerate(group))
    for path, number, result in documents:
        if isinstance(result, ParseError):
            status["NOT READABLE"] += 1
            lines.append({"file": path.name, "error": str(result)})
            continue
        meta = result.metadata
        status[meta.audit_status] += 1
        tiers[meta.extraction_tier] += 1
        kinds[result.document_type, meta.audit_status] += 1
        if heuristics.FOREIGN in meta.confidence_notes:
            other += 1
        else:
            ours[meta.audit_status] += 1
        filled.update(n for n in HEADER if getattr(result, n) not in (None, "UNKNOWN"))
        filled["items"] += bool(result.items)
        if result.document_type != "UNKNOWN":
            missing.update(name for note in meta.confidence_notes if note.startswith("Not found: ") for name in note[11:].split(", "))
        line = {"file": path.name, "tier": meta.extraction_tier, "status": meta.audit_status, "type": result.document_type, "items": len(result.items)}
        if args.answers and (answer := args.answers / f"{path.stem}.json").is_file():
            wanted = json.loads(answer.read_text(encoding="utf-8"))
            wanted = wanted if isinstance(wanted, list) else [wanted]  # a list for a PDF with several documents
            one = compare(result, wanted[number] if number < len(wanted) else {})
            score = [a + b for a, b in zip(score, one)]
            line["right"] = one
        lines.append(line)
    summary = {"files": len(files), "documents": sum(status.values()) - status["NOT READABLE"], "audit_status": dict(status), "in_other_languages": other,
               "english_and_french": dict(ours), "tiers": dict(tiers),
               "by_type": {f"{kind} {state}": n for (kind, state), n in sorted(kinds.items())}, "fields_found": dict(filled),
               "missing_in_invoices_and_orders": dict(missing),
               "seconds": round(time.time() - start), "peak_memory_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024}
    if args.answers:
        summary["header_fields_right"], summary["items_right"] = f"{score[0]} of {score[1]}", f"{score[2]} of {score[3]}"
    print(json.dumps(summary, indent=2))
    if args.report:
        args.report.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")


if __name__ == "__main__":
    main()
