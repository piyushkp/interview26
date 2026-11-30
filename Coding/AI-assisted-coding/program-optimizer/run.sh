#!/bin/bash
# Runs every test from solution/ so the relative "data/program_N.txt" paths resolve.
set -e
cd "$(dirname "$0")/solution"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s ../tests -p '*.py' -v "$@"
