#!/bin/bash
S=$HOME/sap-test-work; docker run --rm --network none --memory 2g -v $HOME/Projects/sap2data:/app:ro -v $S:$S:ro --tmpfs /tmp/x --entrypoint python sap2data -W ignore "$@"
