#!/bin/bash
source "$(dirname "$0")/common.sh"
dev_python -m pytest -q -p no:cacheprovider tests/test_synthetic.py -k "$1" 2>&1 | tail -n "${2:-25}"
