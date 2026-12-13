# Contributing to IPMI

Thanks for helping. [Development](docs/Development.md) is the map of the code: where things live and how the data
flows. This page has the checks, the rules every change keeps, and how a release is made.

## Checking a change

Every check runs on Python 3.14 (what Home Assistant 2026.11 runs on), the same way on Gitea, on GitHub and by hand:

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements-ci.txt   # ruff, mypy
python -m pip install -r requirements_test.txt                                      # Home Assistant, pytest, pyghmi
ruff check && ruff format --check
pytest
node --test tests/frontend/*.test.mjs
python3 scripts/build_package.py
```

The strict type check runs against the newest Home Assistant, which the tests' plugin doesn't support yet, so it
needs a virtual environment of its own: `scripts/install.sh types`, then `scripts/check.sh types` (mypy, with the
settings in `pyproject.toml`). Every function is fully typed, and a method that overrides one is marked `@override`.

`scripts/install.sh all` and `scripts/check.sh all` run exactly these (they're what the workflows call); use a
virtual environment. On a machine whose Python is older, `uv venv -p 3.14 .venv` and
`uv pip install --python .venv -r requirements_test.txt` give you one. hassfest and the Marketplace's HACS action
only run on GitHub. [tests/README.md](tests/README.md) lists what each test checks.

## Standards for every change

- **Readable over clever.** Write code a newcomer can follow on the first read. Prefer a few plain lines with a named
  variable to a dense one-liner, a nested conditional expression, or a trick that needs a comment to decode.
- **Comment the why.** Every function and class has a docstring. Comments explain why the code does something
  non-obvious (a quirk of the BMC, a Home Assistant rule, a deliberate trade-off), not what each line does.
- **Keep names consistent.** The same words for the same things, Home Assistant's conventions for entities and config
  entries, `snake_case` in Python and `camelCase` in JavaScript.
- **Keep the docs in step.** Docstrings, comments, the pages under `docs/`, the README and CHANGELOG.md change in the
  same commit as the code they describe.
- **Keep the tests green.** Every change keeps existing behaviour and passes every check. A bug fix adds the
  situation that caused it to the tests.
- **No new dependencies without approval.** Ask in an issue before adding a library (to `manifest.json`, the
  requirements files or CI). The integration has none (`manifest.json`'s requirements are empty): it talks IPMI
  with its own code (`rmcp.py`), on Python and the cryptography library Home Assistant ships. pyghmi is a test
  dependency only.
- **Validate what the BMC sends.** A reply of the wrong length or shape counts as missing; one bad sensor never
  fails the whole update; an optional read the BMC doesn't support leaves only its entities unknown.
- **Never send a BMC an OEM command it isn't known to support.** Vendor commands differ between makes, and a
  neighbouring command byte can be destructive (ASRock's 0x3A 0xDC is a factory reset). OEM commands go only to the
  makes they're documented for, with the source in `docs/`.
- **No secrets in logs.** Never log the login, raw replies, serial numbers or addresses; diagnostics redact them.

### Test layout

```text
tests/
  README.md               what each file checks
  conftest.py             custom integrations on, sessions pointed at the fake BMCs, no network scan, a set-up server
  fake_bmc.py             the fake BMCs
  test_init.py            setup, unload, a BMC that's unreachable or refuses the login, the groups
  test_config_flow.py     adding a server, reauthentication, reconfigure, the Configure form, every error
  test_discovery.py       the network scan, adding a found server, following a BMC to a new address (scan, DHCP)
  test_<platform>.py      sensor, binary_sensor, button, switch, select, number, event
  test_entity.py          the in-place entity ID change rule
  test_diagnostics.py     diagnostics, and that nothing in TO_REDACT survives
  test_dashboard.py       the Home Lab dashboard's model, settings and websocket
  test_client.py          the BMC client against the fake BMCs
  test_decoders.py        sensor records and readings, event log entries, FRU data and the state tables
  test_rmcp.py            the RMCP+ session against pyghmi's test BMC and a strict BMC, and the presence ping
  test_strings.py         names, labels, icons, the manifest and the dashboard's files
  test_release.py         the release scripts, version agreement, workflows, pinning and no telemetry
  frontend/               node --test files for the dashboard's helpers (no npm packages)
```

Set a server up the way Home Assistant does (`MockConfigEntry(...).add_to_hass(hass)` and
`hass.config_entries.async_setup`), and read entities through `hass.states`. The tests never touch the network.

### The Marketplace

`hacs.json` names the integration and the oldest Home Assistant it works with: `2026.11.0`. Raise it whenever the
code needs a newer release; the README's and Installation's **Needs:** lines must say the same, and
`tests/test_release.py` fails if they don't. `zip_release` stays off: the Marketplace installs
`custom_components/ipmi/` straight from the tagged source. Users add the repository as a custom repository (the
README's Marketplace button).

### Only the latest Home Assistant

IPMI targets the current Home Assistant release only. When a release changes an API, move to the new way and raise
the minimum, rather than keeping code for older versions; opt in to new behaviour straight away (as with 2026.11's
in-place entity ID change). Write for Home Assistant's current conventions: no `from __future__ import annotations`,
`probatio` rather than `voluptuous` for schemas, entity names and icons from `translations/en.json` and `icons.json`
by translation key, and no URLs in translations (pass them as `description_placeholders`; hassfest rejects them).

## Commits

[Conventional Commits](https://www.conventionalcommits.org/): a type, then a short summary in the imperative, lower
case. A release commit ends its subject with `, release <version>`:

```text
feat: a Web UI button per server, release 2026.11.29

One or two sentences on what changed for the user and why:
- first change
- second change
```

Types: `feat`, `fix`, `ci`, `docs`, `refactor`, `test`, `chore`. A breaking change (entity IDs, states, removed
options) adds `!` (`feat!: ...`) and a `BREAKING CHANGE:` paragraph, and is agreed first. The only trailer used is
`Co-authored-by:` for a human contributor whose work is applied.

## Releasing

Gitea is the main copy of this repository. It push-mirrors to GitHub, the public copy the Marketplace installs from,
so every link in the docs and release notes points at GitHub.

**Versions are dates**: `YYYY.M.D` with no leading zeros (`2026.11.29`, `2026.1.5`), in US Eastern time, and a fourth
number from 2 for another release the same day (`2026.11.29.2`). That's Home Assistant's own format, and it sorts
correctly in the Marketplace (a `-R2` suffix would count as a pre-release). There are no pre-releases. The version
lives in one place, `custom_components/ipmi/manifest.json`.

To cut a release:

1. Make the change, with its docs and tests.
2. Bump `version` in `manifest.json`.
3. Add `## <version>` at the top of [CHANGELOG.md](CHANGELOG.md) (move anything under `## Unreleased` into it):
   user-facing bullets first, developer-only changes under `### Repository`.
4. Run every check above.
5. Commit on `main` (`<type>: <summary>, release <version>`), and tag it: `git tag -a v<version> -m "IPMI <version>"`.
6. Push both to Gitea: `git push origin main v<version>`.

A change to documentation only (README, `docs/`, the root `.md` files) isn't a release: commit it as
`docs: <what changed>` with no version bump or tag, and add a bullet under `## Unreleased` → `### Repository` only if
readers should notice it.

What happens next:

- Gitea's **Release** workflow (`.gitea/workflows/release.yml`) checks the tag matches the manifest and CHANGELOG.md,
  runs every check, builds `ipmi.zip` (repeatable, byte for byte) and publishes the release on Gitea, titled
  `V<version>`, with install steps and that version's changelog section as notes. **Actions → Release → Run
  workflow** with the version does the same for a commit that has no tag yet.
- Gitea's push mirror sends the commits and the tag to GitHub (on each push, and every 8 hours). Every mirror push
  starts GitHub's **Release** workflow, which publishes each version tag GitHub has no release for yet, oldest first,
  with the same files, title and notes. The Marketplace picks it up from there.
- **Never** create tags or releases on GitHub, and never delete or move a tag on Gitea: the mirror makes GitHub's
  tags match Gitea's, so a deleted tag disappears from GitHub too and its release turns into a draft. Fix a bad
  release with a new one.
- **A release that doesn't appear on GitHub:** check the mirror ran (Gitea → Settings → Repository → Mirror settings
  → Synchronize now), then GitHub's Actions tab → Release. Running it by hand (Run workflow) publishes every missing
  release. A failed check there means the release needs a fix in a new version.

**Pinning.** Everything CI uses from outside the repository is pinned: GitHub actions by commit SHA (with the tag in
a comment), Gitea's container image by digest, ruff by version and hashes in `requirements-ci.txt`, and the test
dependencies exactly in `requirements_test.txt`. To update one, look up the new SHA, digest or version, read what
changed (including any telemetry), replace every occurrence (`grep -rn` the old value) and ship it as a release.
There's no Dependabot or Renovate: GitHub is a read-only mirror, so their pull requests could never merge.

**No telemetry, ever**, in the integration, its dependencies, CI or tools. Every workflow's `env:` starts with
`GH_TELEMETRY: "false"` and `DO_NOT_TRACK: "1"` (and switches off gh's and pip's update checks), and
`tests/test_release.py` fails if one doesn't. [Privacy](docs/Privacy.md#telemetry) lists every tool checked.

**Workflows.** Gitea's use no actions (they come from GitHub): each job runs in `python:3.14-trixie`, pinned by
digest, and fetches the code with git. Every workflow runs steps with bash, and every shared step is a script in
`scripts/`, so Gitea and GitHub run the same code. Workflows that run on pull requests fetch with plain git rather
than `actions/checkout`. Set an Actions variable `GITEA_INTERNAL_URL` (for example `http://gitea-server:3000`) when
the runner's jobs can't reach Gitea at its public address.

### The Marketplace listing

The HACS action (`.github/workflows/validate.yml`) needs the GitHub repository's description and topics set, and
issues turned on; the push mirror doesn't copy those. Suggested description: "Monitor and control servers through
their BMC (IPMI 2.0) in Home Assistant." Topics: `home-assistant`, `hacs`, `homeassistant-integration`,
`home-assistant-custom`, `ipmi`, `homelab`.

## Reporting bugs

[Open an issue](https://github.com/soullink9/HA-Marketplace-IPMI/issues/new/choose) with your Home Assistant version,
the integration's version, your board and BMC firmware, what you did and what you expected, and the log
(**Settings → System → Logs**, search for `ipmi`). Download diagnostics from the server's device page helps too.
Security problems go through [SECURITY.md](SECURITY.md) instead.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
