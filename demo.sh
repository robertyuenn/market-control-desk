#!/bin/sh
# Shows the desk working on invented prices and real SEC figures. No key is needed.
# It works only inside this folder: a Python environment in .venv, downloads in data/, results in
# output/. The first run reads about 105 companies from data.sec.gov and takes a minute or two.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt
.venv/bin/python run_daily.py --source sample "$@"
echo
echo "Open output/sample/status.txt, coverage.csv, checks.csv and figures.csv to look further."
