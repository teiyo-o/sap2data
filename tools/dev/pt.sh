#!/bin/bash
# pt.sh K: run tests against the code on disk
cd ~/Projects/sap2data; docker run --rm --network none --memory 2g -v $PWD:/app:ro -v "$PWD/models:/app/models:ro" --tmpfs /tmp --entrypoint python sap2data -m pytest -q -p no:cacheprovider tests/test_synthetic.py -k "$1" 2>&1 | tail -${2:-25}
