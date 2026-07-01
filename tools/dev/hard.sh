#!/bin/bash
# hard.sh NAME args...: make PDFs in the scratch folder
S=$HOME/sap-test-work; mkdir -p $S/$1
docker run --rm --network none --user $(id -u) -v $HOME/Projects/sap2data:/app:ro -v $S/$1:/o --entrypoint python sap2data -W ignore -m tests.generators.generate_hard /o "${@:2}"
