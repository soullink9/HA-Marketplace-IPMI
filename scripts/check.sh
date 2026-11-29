#!/usr/bin/env bash
# Every check a change and a release must pass, the same on Gitea, on GitHub and by hand (after scripts/install.sh):
#   scripts/check.sh lint     ruff's lint and format checks
#   scripts/check.sh tests    the Python tests (pytest), the frontend tests (node --test), and building ipmi.zip
#   scripts/check.sh all      both (the default)
set -euo pipefail
cd "$(dirname "$0")/.."

what="${1:-all}"
if [[ "$what" == "lint" || "$what" == "all" ]]; then
  ruff check
  ruff format --check
fi
if [[ "$what" == "tests" || "$what" == "all" ]]; then
  python -m pytest
  node --test tests/frontend/*.test.mjs
  # builds dist/ipmi.zip and checks it installs as custom_components/ipmi/ (check_package.py)
  python scripts/build_package.py
fi
