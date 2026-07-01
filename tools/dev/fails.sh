#!/bin/bash
# fails.sh SET [lines] [width]
S=$HOME/sap-test-work; grep -v ^OK $S/out_$1/all | sort -R --random-source=<(yes) | sed -E 's/^(\w+) \S+ (\S+)/\1 \2/; s/.*(CRASH \S+).*\/ (.*)$/\1 \2/' | cut -c1-${3:-260} | head -${2:-15}
