#!/bin/bash
cd ~/Projects/sap2data; S=$HOME/sap-test-work; mkdir -p $S/devnew
docker run --rm --network none --user $(id -u) -v $PWD:/app:ro -v $S/devnew:/o --entrypoint python sap2data -W ignore -m tests.generators.generate_synthetic /o
