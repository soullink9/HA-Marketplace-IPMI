#!/usr/bin/env bash
# Installs what the checks need, the same way on Gitea, on GitHub and by hand:
#   scripts/install.sh lint    ruff and mypy only (pinned by version and hash in requirements-ci.txt)
#   scripts/install.sh types   those, and the Home Assistant mypy checks against (requirements_types.txt); not in the
#                              same environment as "all", whose tests run on an older Home Assistant
#   scripts/install.sh all     ruff, the test dependencies (requirements_test.txt, which bring Home Assistant) and Node
#                              for the frontend tests (from the Debian image's packages when it isn't there already)
# Run it in a throwaway environment (a CI job, or a virtual environment): it installs into the current Python.
set -euo pipefail
cd "$(dirname "$0")/.."

what="${1:-all}"
python -m pip install --require-hashes --only-binary=:all: -r requirements-ci.txt
if [[ "$what" == "lint" ]]; then
  exit 0
fi
if [[ "$what" == "types" ]]; then
  python -m pip install -r requirements_types.txt
  exit 0
fi
python -m pip install -r requirements_test.txt
if ! command -v node > /dev/null; then
  # Gitea's job container (python:<version>-trixie) has no Node; GitHub's runner has one already
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends nodejs > /dev/null
fi
node --version
