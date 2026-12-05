#!/bin/bash
source "$(dirname "$0")/common.sh"
if [[ ${1:-} == nomem ]]; then
  shift
  set -- --ignore=tests/test_memory.py "$@"
fi
dev_python -m pytest -q -p no:cacheprovider "$@" | tee "$S/pytest.log"
