#!/bin/bash
source "$(dirname "$0")/common.sh"
[[ $1 =~ ^[a-zA-Z0-9_-]+$ ]] || exit 2
mkdir -p "$S/$1"
dev_python -W ignore -m tests.generators.generate_hard "tests/output/$1" "${@:2}"
