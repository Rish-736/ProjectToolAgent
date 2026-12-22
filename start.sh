#!/bin/sh
# Starts ProjectToolAgent on Mac and Linux:  sh start.sh
# The first start installs what it needs.
cd "$(dirname "$0")" || exit 1

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python was not found. Install Python 3.11 or newer from https://www.python.org/downloads/"
    exit 1
fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo "Your Python is too old. Install Python 3.11 or newer from https://www.python.org/downloads/"
    exit 1
fi
if [ ! -x .venv/bin/python ]; then
    echo "First start: preparing ProjectToolAgent. This can take a few minutes."
    python3 -m venv .venv || exit 1
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
    echo "Installing what ProjectToolAgent needs. This can take a few minutes."
    .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt || {
        echo "The installation did not finish. Check your internet connection and run this again."
        exit 1
    }
    cp requirements.txt .venv/installed.txt
fi
exec .venv/bin/python -m app
