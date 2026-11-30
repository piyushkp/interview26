#!/bin/bash
# Usage: ./run.sh [solution|original] [parts...]   (default: solution, parts 1 2 3 4)
#   e.g. ./run.sh solution 1 2 3 4
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
VARIANT="${1:-solution}"
shift
PARTS="${*:-1 2 3 4}"
MODULES=""
for p in $PARTS; do
  MODULES="$MODULES $(ls tests/test_part${p}_*.py | sed 's#/#.#; s#\.py$##' | tr '\n' ' ')"
done
PYTHONPATH="$VARIANT:." python3 -m unittest -v $MODULES
