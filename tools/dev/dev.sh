#!/bin/bash
source "$(dirname "$0")/common.sh"
dev_python -W ignore -m tests.generators.generate_synthetic tests/output/devnew
