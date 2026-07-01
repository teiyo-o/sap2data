#!/bin/bash
# test.sh: the whole test suite in the image, in parts side by side
cd ~/Projects/sap2data; S=$HOME/sap-test-work; mkdir -p $S/tests; rm -f $S/tests/*
t(){ docker run --rm --memory 2g --network none -v "$PWD/models:/app/models:ro" -v "$PWD/.gitignore:/app/.gitignore:ro" --tmpfs /tmp --entrypoint python sap2data -m pytest -q -p no:cacheprovider "${@:2}" > $S/tests/$1.txt 2>&1; }
[ "$1" = nomem ] || t memory tests/test_memory.py -s &
t model tests/test_synthetic.py -k "model or impossible or confirms or True" &
t tricks tests/test_synthetic.py -k "every_known_trick" &
t mixtures tests/test_synthetic.py -k "mixtures or never_looked_at" &
t rest tests/test_synthetic.py -k "not (model or impossible or confirms or True or every_known_trick or mixtures or never_looked_at)" &
wait; tail -n 3 $S/tests/*.txt; grep -h "^FAILED\|MB" $S/tests/*.txt
