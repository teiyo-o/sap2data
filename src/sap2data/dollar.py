"""What a lone "$" means. Nothing is assumed: a person chooses CAD or USD once, and what a document itself says always counts more."""

import json
import os
from pathlib import Path

from .heuristics import DOLLAR_IN_CANADA, DOLLAR_OPEN
from .llm_fallback import AUDIT_NOTES
from .schemas import Metadata, SapDocument

CHOICES = ("CAD", "USD")
_OPEN = {
    DOLLAR_OPEN: CHOICES,
    DOLLAR_IN_CANADA: ("CAD",),
}  # the notes that the choice answers. A document that names other countries or currencies has another note
_CHOSEN = ". {} was chosen in the settings"

def _file():
    folder = os.environ.get("SAP_PARSE_SETTINGS")
    if folder:
        return Path(folder) / "settings.json"

    src = Path(__file__).resolve().parents[1]
    return src.parent / "settings.json" if src.name == "src" else Path.cwd() / "settings.json"

def read():
    """The saved choice: "CAD", "USD", or None if there is none, or if the file cannot be understood."""
    try:
        choice = json.loads(_file().read_text(encoding="utf-8"))["dollar"]
    except (AttributeError, OSError, ValueError, KeyError, TypeError):
        return None

    return choice if choice in CHOICES else None

def save(choice):
    """Keep the choice for the next time. False if there is no folder for it."""
    check(choice)
    file = _file()
    try:
        # Docker mounts this single file. Replacing its inode would break the mount.
        file.write_text(json.dumps({"dollar": choice}) + "\n", encoding="utf-8")
    except (AttributeError, OSError):
        return False

    return True

def check(choice):
    if choice is not None and choice not in CHOICES:
        raise ValueError(f"A lone '$' can be {' or '.join(CHOICES)}, or None if that is not known")

    return choice

def isOpen(document):
    """Would a choice give this document its currency?"""
    return document.currency is None and any(n in _OPEN for n in document.metadata.confidence_notes)

def settle(document, choice):
    """The document with the chosen dollar, checked again. An earlier choice is replaced, or taken back with None. Unchanged if the choice says nothing about it."""
    for place, note in enumerate(document.metadata.confidence_notes):
        found = next((o for o in _OPEN if note == o or note in [o + _CHOSEN.format(c) for c in CHOICES]), None)
        if found is None or note == found and document.currency is not None:
            continue

        currency = choice if choice in _OPEN[found] else None
        if currency == document.currency:
            return document

        notes = list(document.metadata.confidence_notes)
        notes[place] = found + _CHOSEN.format(currency) if currency else found
        notes = [n for n in notes if not n.startswith(AUDIT_NOTES)]
        meta = {**document.metadata.model_dump(), "confidence_notes": notes, "audit_status": "INCOMPLETE"}
        return SapDocument(**{**document.model_dump(), "currency": currency, "metadata": Metadata(**meta)})

    return document
