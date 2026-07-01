#!/bin/bash
# run.sh SET...: score sets one after the other, never more than 6 containers at once
S=$HOME/sap-test-work
for s in "$@"; do echo "== $s"; if [ $s = old ]; then $S/old.sh 6; else $S/score.sh $s "" 6 | cut -c1-300; fi; done
