#!/bin/bash
set -e
cd "$(dirname "$0")"
PYTHONPATH=solution/src python3 solution/src/main.py || true
PYTHONPATH=solution/src python3 -m unittest discover -s tests -p 'test_*.py' -v
