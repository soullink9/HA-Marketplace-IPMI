# Contributing to IPMI

Thanks for helping. [Development](docs/Development.md) is the map of the code: where things live, how the data
flows, and how to run the simulation. This page has the rules every change keeps and how to release one.

## Checking a change

```
python3 -m pip install --require-hashes --only-binary=:all: -r requirements-ci.txt
ruff check && ruff format --check
python3 tests/test_client.py
python3 tests/test_pyghmi.py
python3 tests/test_strings.py
python3 tests/test_release.py
python3 scripts/build_package.py
```

These need Python 3.14 and nothing else: IPMI supports only the latest Home Assistant (2026.11 and newer), which runs
on 3.14, so that's what the workflows use. `test_client.py` runs the BMC client against fake BMCs (it stands in for
pyghmi), `test_pyghmi.py` runs it with the real pyghmi against pyghmi's own test BMC, `test_strings.py` checks every name, label and icon, `test_release.py` checks the release scripts and the
workflows, and `build_package.py` builds `dist/ipmi.zip` and checks it installs.

Before a release, also run the whole integration in a real Home Assistant (CI can't: installing Home Assistant needs
packages built from source):

```
python3 -m pip install homeassistant==2026.11.3 home-assistant-frontend==20261028.8
python3 tests/test_home_assistant.py
``` Gitea's runner runs
all of these on every push (`.gitea/workflows/test.yml`); on GitHub the same checks run plus Home Assistant's
`hassfest` and the Marketplace's own checks, which come from GitHub and can only run there.
[tests/README.md](tests/README.md) lists what each test checks.

## Standards for every change

- **Readable over clever.** Write code a newcomer can follow on the first read. Prefer a few plain lines with a named
  variable to a dense one-liner, a nested conditional expression, or a trick that needs a comment to decode.
- **Comment the why.** Every function and class has a docstring. Comments explain why the code does something
  non-obvious (a quirk of the device or service, a Home Assistant rule, a deliberate trade-off), not what each line
  does.
- **Keep names consistent.** Follow the names already used in the integration: the same words for
  the same things, Home Assistant's conventions for entities and config entries, `snake_case` for Python names and
  `camelCase` for JavaScript.
- **Keep the docs in step.** When you change a function, class or behaviour, update its docstring, its comments and the
  pages under `docs/` (and the README) that describe it in the same commit.
- **Keep the tests green.** Every change keeps existing behaviour and passes all of the tests. When you
  fix a bug, add the situation that caused it to the tests so it stays fixed.
- **No new dependencies without approval.** Don't add a third-party library (to a `manifest.json`, a
  `requirements.txt` or CI) without asking in an issue first. The integration depends on one:
  [pyghmi](https://opendev.org/x/pyghmi) (pinned in `manifest.json`), OpenStack's pure-Python IPMI library, so
  Home Assistant needs no `ipmitool` installed. CI installs only `ruff`.
- **Never send a BMC an OEM command it isn't known to support.** Vendor (OEM) commands differ between makes, and a
  neighbouring command byte can be a destructive write (ASRock's 0x3A 0xDC is a factory reset). OEM commands go
  only to the makes they're documented for, with the source in `docs/`.

### Test layout

The tests use these names:

```
tests/
  fake_bmc.py             fake BMCs behind a stand-in for pyghmi
  test_client.py          the BMC client against the fake BMCs
  test_pyghmi.py          the BMC client with the real pyghmi, against pyghmi's test BMC
  test_strings.py         names, labels and icons
  test_release.py         the release scripts and the workflows
  test_home_assistant.py  the whole integration in a real Home Assistant (run by hand before a release)
```

Every `test_*.py` is a plain script, not a pytest suite: run it with `python3` from the repository root, and it
exits non-zero if any check fails.

### The Marketplace

`hacs.json` at the root is the Marketplace's file: the name it lists and the oldest Home Assistant version the
integration works with. Keep that version in step with the README's requirements.

### Only the latest Home Assistant

IPMI targets the current Home Assistant release only. When a new release changes an API, move to the new way and
raise `homeassistant` in `hacs.json` (and the README) to that release, rather than keeping code for older versions.
Write for Home Assistant's current conventions: no `from __future__ import annotations` (Python 3.14 evaluates
annotations lazily), `probatio` rather than `voluptuous` for schemas, and entity names and icons from
`translations/en.json` and `icons.json` by translation key rather than in the code.

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org/): a type, an optional scope, then a short summary in
the imperative.

```
feat: add a diagnostics download
fix: keep the last value when the service is briefly unreachable
refactor: split the coordinator's update into steps
docs: explain the safety settings
test: cover a reply with a missing field
chore: update the CI actions
```

## Releasing

Gitea is the main copy of this repository. It push-mirrors to GitHub, which is the public copy: the Marketplace
installs from GitHub's releases, so every link in the docs and release notes points there.

1. Bump `version` in `custom_components/ipmi/manifest.json`. Versions go up together: there is only this one.
2. Add the release to the top of [CHANGELOG.md](CHANGELOG.md), under a heading `## X.Y.Z (date)` (move what's under
   `## Unreleased` into it).
3. Run the checks above.
4. Commit and push to Gitea, then publish with Gitea's **Release** workflow (`.gitea/workflows/release.yml`),
   either way:
   - **Actions → Release → Run workflow**, and enter the version without the `v` (for example `1.2.1`). It
     creates the tag `v1.2.1` on the commit it releases.
   - or push a version tag: `git tag v1.2.1 && git push origin v1.2.1`.

   The workflow checks the version matches the manifest and `CHANGELOG.md` (`scripts/release_notes.py`), runs every
   check, builds `ipmi.zip` and checks it installs as `custom_components/ipmi/` (`scripts/build_package.py`), and
   publishes the release on Gitea with the zip and notes: install steps, then that version's changelog section
   (`scripts/publish_gitea_release.py`). A version with a suffix (`-beta`) is published as a pre-release. If any
   check fails, nothing is published. Running it again for the same version updates the release and replaces its
   zip.

5. Gitea's push mirror then sends the commits and the new tag to GitHub, at its next push (every 8 hours). Every push
   from it starts GitHub's own **Release** workflow (`.github/workflows/release.yml`), which publishes each version
   tag that has no GitHub release yet: the same checks, then the same files (the builds are repeatable, byte for
   byte), title and notes, so GitHub's releases match Gitea's. The Marketplace picks it up from GitHub. If GitHub is
   down, the mirror catches up later; the Gitea release is already done. Don't make releases or tags on GitHub
   itself: the mirror deletes tags Gitea doesn't have, and GitHub follows Gitea on its own.

The Gitea workflows use no actions (`actions/checkout` and the like download from GitHub): each job runs in a plain
image from Docker Hub (`python:3.14-trixie`) and fetches the code from Gitea with git, so testing and releasing
keep working when GitHub can't be reached. Only `ruff` comes from PyPI.

Everything CI runs from outside the repository is pinned, so an upstream change can't slip into a run that can
publish a release: GitHub actions by commit SHA (the tag or branch it was taken from is in a comment), the Gitea
image by digest, and `ruff` by version and hash in `requirements-ci.txt`. To update one, look up the new SHA, digest
or version yourself, check what changed, and replace it everywhere it appears (`grep -rn` for the old value).
No telemetry, ever: nothing in the integration, its dependencies, CI or its tools may send analytics, usage data or
update checks, and the docs load nothing from other sites (no remote images or badges). Every workflow sets
`GH_TELEMETRY: "false"`, `GH_NO_UPDATE_NOTIFIER: "1"`, `GH_NO_EXTENSION_UPDATE_NOTIFIER: "1"`,
`PIP_DISABLE_PIP_VERSION_CHECK: "1"` and `DO_NOT_TRACK: "1"` at the top; `tests/test_release.py` checks every
workflow sets them, and `tests/test_strings.py` that no Markdown file loads a remote image. Keep them in a new
workflow, turn off any telemetry a new tool has, and check a new or updated dependency for any. GitHub's release workflow grants write access only to the job that publishes, and no checkout keeps the token. When the runner's jobs can't reach Gitea at
its public address (a runner on the same Docker network as Gitea, say), set an Actions variable `GITEA_INTERNAL_URL`
to the address they can reach (`http://gitea-server:3000`); both workflows and the publish script use it.

Keep every tag on Gitea: the push mirror makes GitHub's tags match Gitea's, so a tag missing from Gitea is deleted on
GitHub, and the GitHub release on it turns into a draft.

## The Marketplace listing

The Marketplace installs from the public copy on GitHub. What it needs, and where it lives here:

| Requirement | Where |
|---|---|
| `hacs.json` at the root with `name`, and the oldest Home Assistant (`homeassistant`) | `hacs.json` |
| One integration in `custom_components/`, its `manifest.json` with `domain`, `name`, `version`, `documentation`, `issue_tracker`, `codeowners`, and one to three known `categories` | `custom_components/ipmi/manifest.json` |
| Its icon in `brand/icon.png` (and `icon@2x.png`) inside the integration folder | `custom_components/ipmi/brand/` |
| A `README.md` at the root | `README.md` (parts wrapped in `ha-marketplace:exclude` comments are only shown on GitHub) |
| The HACS action passing with nothing ignored, and hassfest passing | `.github/workflows/validate.yml`, `.github/workflows/ci.yml` |
| A published GitHub release whose tag matches the manifest's `version` | `.github/workflows/release.yml` (from Gitea's tags) |
| On GitHub: a description, topics, and issues turned on | the GitHub repository's settings (not in the code) |

`tests/test_strings.py` checks the files' part of this. Until it's in the default catalog, anyone can add it from
its link (the Marketplace button in the README).

To get it into the default catalog, once the above is true on GitHub:

1. Fork [hacs/default](https://github.com/hacs/default) and branch from `master`.
2. Add `"soullink9/HA-Marketplace-IPMI"` to the `integration` file, in alphabetical order.
3. Open the pull request from your own account and fill in its template: links to the latest release, a passing
   Validate (HACS action) run and a passing hassfest run (the CI workflow's hassfest job).

After it's merged, the Marketplace picks it up within about ten hours. Releases after that need nothing more.

## Reporting bugs

[Open an issue](https://github.com/soullink9/HA-Marketplace-IPMI/issues/new/choose) with your Home Assistant version, the integration's version,
what you did and what you expected. The log helps: **Settings → System → Logs**, search for `ipmi`.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
