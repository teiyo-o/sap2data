"""Load JSON results into an SQLite database. A document that is already there is replaced.

    python -m tools.json_to_sqlite output/ sap.db
"""
import argparse
import json
import sqlite3
from pathlib import Path

HEADER = {"document_number": "TEXT", "document_type": "TEXT", "document_date": "TEXT", "vendor_id": "TEXT", "currency": "TEXT",
          "net_total": "REAL", "tax_amount": "REAL", "other_charges": "REAL", "gross_total": "REAL"}
META = {"extraction_tier": "TEXT", "audit_status": "TEXT"}
ITEM = {"item_no": "TEXT", "material": "TEXT", "description": "TEXT", "quantity": "REAL", "unit": "TEXT", "unit_price": "REAL", "price_per": "REAL",
        "discount_percent": "REAL", "discount": "REAL", "line_total": "REAL", "reference": "TEXT", "reference_date": "TEXT"}


def load(files, database):
    """Returns the number of documents that were loaded."""
    connection = sqlite3.connect(database)
    count = 0
    try:
        with connection:
            columns = ", ".join(f"{name} {kind}" for name, kind in (HEADER | META).items())
            connection.execute(f"CREATE TABLE IF NOT EXISTS documents (source_file TEXT, first_page INTEGER, {columns}, confidence_notes TEXT, PRIMARY KEY (source_file, first_page))")
            if not any(column[1] == "first_page" for column in connection.execute("PRAGMA table_info(documents)")):
                raise ValueError(f"{database} was made by an older version: use a new file")
            columns = ", ".join(f"{name} {kind}" for name, kind in ITEM.items())
            connection.execute(f"CREATE TABLE IF NOT EXISTS items (source_file TEXT, first_page INTEGER, position INTEGER, {columns}, "
                               "PRIMARY KEY (source_file, first_page, position), FOREIGN KEY (source_file, first_page) REFERENCES documents)")
            for file in files:
                data = json.loads(Path(file).read_text(encoding="utf-8"))
                for document in data if isinstance(data, list) else [data]:
                    meta = document["metadata"]
                    key = [meta["source_file"], meta["first_page"]]
                    row = [*key, *(document[n] for n in HEADER), *(meta[n] for n in META), "\n".join(meta["confidence_notes"])]
                    connection.execute(f"INSERT OR REPLACE INTO documents VALUES ({', '.join('?' * len(row))})", row)
                    connection.execute("DELETE FROM items WHERE source_file = ? AND first_page = ?", key)
                    connection.executemany(f"INSERT INTO items VALUES ({', '.join('?' * (len(ITEM) + 3))})",
                                           [[*key, n, *(item[c] for c in ITEM)] for n, item in enumerate(document["items"], 1)])
                    count += 1
    finally:
        connection.close()
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("source", type=Path, help="a JSON file, or a folder with JSON files")
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    files = sorted(args.source.glob("*.json")) if args.source.is_dir() else [args.source]
    print(f"{load(files, args.database)} documents in {args.database}")


if __name__ == "__main__":
    main()
