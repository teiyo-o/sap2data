"""Write validated documents as JSON or YAML, to a file or to stdout."""

import json
import sys
from pathlib import Path

import yaml

FORMATS = ("json", "yaml")

def dumps(documents, fmt="json"):
    """The text for one SapDocument, or for a list of them."""
    if fmt not in FORMATS:
        raise ValueError(f"Unknown format: {fmt}")

    many = isinstance(documents, (list, tuple))
    data = [d.model_dump(mode="json") for d in documents] if many else documents.model_dump(mode="json")
    if fmt == "json":
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"

    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)

def write(document, folder, fmt="json", name=None):
    """Write FOLDER/NAME.json or .yaml and return its path. The file appears only once it is complete."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    target = folder / f"{name or Path(document.metadata.source_file).stem}.{fmt}"
    partial = target.with_name(target.name + ".part")
    partial.write_text(dumps(document, fmt), encoding="utf-8")
    partial.replace(target)

    return target

def toStdout(documents, fmt="json"):
    sys.stdout.write(dumps(documents, fmt))
    sys.stdout.flush()
