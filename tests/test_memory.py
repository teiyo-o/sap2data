"""Peak memory of a whole process, for every tier."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.generators.generate_synthetic import make
from sap2data import llm_fallback

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "tests" / "samples"
LIMIT = 1800
# Reads the files in a new process, and measures it from outside with psutil and from inside with getrusage
CODE = """
import json, resource, sys
from sap2data import parse_many
tiers = [d.metadata.extraction_tier for _, d in parse_many(sys.argv[2:], use_llm=sys.argv[1] == "llm")]
import psutil
print(json.dumps([tiers, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, psutil.Process().memory_info().rss // 2**20]))
"""


def run(mode, *files):
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", CODE, mode, *map(str, files)], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    tiers, peak, after = json.loads(done.stdout.splitlines()[-1])
    print(f"{mode} {len(files)} files: peak {peak} MB, afterwards {after} MB")
    return tiers, peak, after


def test_tier_1(tmp_path):
    make(tmp_path / "long.pdf", 4, rows=900, lang="en", totals="all")
    tiers, peak, _ = run("rules", tmp_path / "long.pdf", *sorted(DEV.glob("invoice_en*.pdf")))
    assert set(tiers) == {"VECTOR_HEURISTIC"} and peak < 350


def test_tier_2(tmp_path):
    make(tmp_path / "scan.pdf", 4, rows=100, lang="en", totals="all", scanned={})
    tiers, peak, _ = run("rules", tmp_path / "scan.pdf")
    assert tiers == ["OCR_HEURISTIC"] and peak < 500


@pytest.mark.skipif(llm_fallback.modelPath() is None, reason="no model file in models/")
def test_all_tiers_in_one_batch():
    tiers, peak, after = run("llm", DEV / "invoice_unusual_labels.pdf", DEV / "invoice_scan_skewed.pdf", DEV / "invoice_en_ruled.pdf", DEV / "invoice_math_mismatch.pdf")
    assert {"VECTOR_HEURISTIC", "OCR_HEURISTIC", "TINY_LLM_FALLBACK"} == set(tiers)
    assert peak < LIMIT and after < 300
