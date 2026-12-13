"""Release scripts: the version check and notes (scripts/release_notes.py), building and checking the zip
(scripts/build_package.py, scripts/check_package.py), and publishing on Gitea (scripts/publish_gitea_release.py)
against a fake Gitea server; that every workflow turns telemetry off and pins what it uses; and that every place
naming the version or the minimum Home Assistant agrees. The scripts run in both release workflows, so a mistake
here would stop or spoil a release.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_package  # noqa: E402,I001  (scripts/ is put on the path just above)
import check_package  # noqa: E402
import plan_github_releases  # noqa: E402
import release_notes  # noqa: E402

DOMAIN = "ipmi"
REPO = "soullink9/HA-Marketplace-IPMI"
ZIP = f"{DOMAIN}.zip"

TMP = Path(tempfile.mkdtemp())


@pytest.fixture(autouse=True, scope="module")
def remove_tmp():
    """Delete the scratch folder once this file's tests are done."""
    yield
    shutil.rmtree(TMP, ignore_errors=True)


VERSION = json.loads((ROOT / "custom_components" / DOMAIN / "manifest.json").read_text())["version"]


# --- release_notes.py: the tag must match the project's version, and the notes give the zip's address ---------
def notes_script(tag, root=ROOT):
    """Run release_notes.py (from `root`, a copy of the repository when a test changes files) for a tag."""
    notes = TMP / "notes.md"
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "release_notes.py"), tag, REPO, str(notes)],
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout, result.stderr


def repository_copy():
    """The files release_notes.py reads, copied somewhere a test can change them."""
    copy = Path(tempfile.mkdtemp(dir=TMP))
    paths = ["scripts/release_notes.py", "CHANGELOG.md", "hacs.json", f"custom_components/{DOMAIN}/manifest.json"]
    for path in paths:
        (copy / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, copy / path)
    return copy


def test_notes():
    """The version check, the notes and the release's title."""
    code, out, err = notes_script(f"v{VERSION}")
    notes = (TMP / "notes.md").read_text() if code == 0 else ""
    assert code == 0 and out == f"title=V{VERSION}\n", (
        f"the integration's own version: notes written, title given to the workflow ({out.strip()!r} {err.strip()!r})"
    )
    zip_url = f"https://github.com/{REPO}/releases/download/v{VERSION}/{ZIP}"
    assert zip_url in notes and "Marketplace" in notes, (
        "notes say how to install: the Marketplace, or the zip's address"
    )
    assert "docs/Installation.md" in notes, "…and point at the installation page"
    assert "## What's in it" in notes and release_notes.changelog_section(VERSION) is not None, (
        "…then that version's changelog"
    )
    assert not re.search(r"\]\((?!https?:|#)", notes), (
        "every link in the notes is absolute, so it works on the release page"
    )
    assert notes_script(f"V{VERSION}")[0] == 0, "a capital V works too"

    code, _, err = notes_script("v2020.1.1")
    assert code != 0 and "isn't the integration's version" in err, f"another version: refused ({err.strip()})"

    copy = repository_copy()
    manifest = copy / "custom_components" / DOMAIN / "manifest.json"
    data = json.loads(manifest.read_text())
    data["version"] = "2020.1.1"
    manifest.write_text(json.dumps(data))
    code, _, err = notes_script("v2020.1.1", copy)
    assert code != 0 and "no section for 2020.1.1" in err, (
        f"a version with no changelog section: refused ({err.strip()})"
    )

    copy = repository_copy()
    changelog = copy / "CHANGELOG.md"
    changelog.write_text(changelog.read_text().replace(f"## {VERSION}\n", f"## {VERSION}.2\n", 1))
    code, _, err = notes_script(f"v{VERSION}", copy)
    assert code != 0 and "no section" in err, (
        f"only a {VERSION}.2 section: {VERSION} isn't taken for it ({err.strip()})"
    )

    for bad in (
        VERSION,
        f"v{VERSION}\nlatest=true",
        f"v{VERSION}/../x",
        f"v{VERSION} ",
        "v1.2.3",
        "v2026.01.05",
        "v2026.11.29-R2",
        "v2026.11.29.1",
        "v2026.13.1",
        "v2026.11.32",
        "v2026.11.29-beta",
        "v١.٢.٣",
        "",
    ):
        code, _, err = notes_script(bad)
        assert code != 0 and "isn't a version tag" in err, f"not a version tag {bad!r}: refused"
    for good in ("v2026.1.5", "v2026.11.29.2", "v2026.12.31.10"):
        assert release_notes.VERSION_TAG.fullmatch(good), good

    assert release_notes.release_title("2026.11.29.2") == "V2026.11.29.2"


def test_one_tag_pattern():
    """release_notes.py, plan_github_releases.py and Gitea's release workflow accept exactly the same tags."""
    pattern = release_notes.VERSION_TAG.pattern
    assert plan_github_releases.VERSION_TAG.pattern == pattern
    workflow = (ROOT / ".gitea" / "workflows" / "release.yml").read_text()
    assert f"=~ ^{pattern}$ ]]" in workflow


def test_version():
    """The one version is a date (YYYY.M.D, no leading zeros, optional fourth number from 2), with a changelog section."""
    assert release_notes.VERSION_TAG.fullmatch(f"v{VERSION}"), VERSION
    assert release_notes.changelog_section(VERSION), f"CHANGELOG.md has ## {VERSION}"
    text = (ROOT / "CHANGELOG.md").read_text()
    assert text.startswith("# Changelog\n"), "CHANGELOG.md starts with its title"
    first = re.search(r"^## (.+)$", text, re.M).group(1)
    assert first in (VERSION, "Unreleased"), f"the newest section comes first ({first})"


def test_minimum_home_assistant():
    """hacs.json, the README's and Installation's "Needs" lines and CONTRIBUTING.md name the same minimum."""
    minimum = json.loads((ROOT / "hacs.json").read_text())["homeassistant"]
    assert re.fullmatch(r"20\d\d\.\d{1,2}\.0", minimum), f"hacs.json sets the minimum explicitly ({minimum})"
    short = minimum.removesuffix(".0")
    readme = (ROOT / "README.md").read_text()
    installation = (ROOT / "docs" / "Installation.md").read_text()
    contributing = (ROOT / "CONTRIBUTING.md").read_text()
    assert f"**Needs:** Home Assistant {short} or newer." in readme
    assert f"**Needs:** Home Assistant {short} or newer" in installation
    marketplace = contributing.split("### The Marketplace", 1)[1].split("\n#", 1)[0]
    assert f"`{minimum}`" in marketplace, "CONTRIBUTING.md's The Marketplace section names it"
    for blueprint in ROOT.glob("blueprints/**/*.yaml"):
        assert f'min_version: "{minimum}"' in blueprint.read_text(), blueprint.name


# --- build_package.py and check_package.py: what installs as custom_components/<domain>/ ---------------------
def make_zip(name, files):
    """A zip with the given {name: content}."""
    path = TMP / name
    with zipfile.ZipFile(path, "w") as archive:
        for member, data in files.items():
            archive.writestr(member, data)
    return path


def built_files():
    """The real build's files, as {name: bytes}, to make broken copies of."""
    with zipfile.ZipFile(ROOT / "dist" / ZIP) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_package():
    """The real build passes; every kind of broken zip is refused."""
    first = build_package.build()
    first_bytes = first.read_bytes()
    assert check_package.problems_in(first) == [], f"the real build: dist/{ZIP} passes the install check"
    assert build_package.build().read_bytes() == first_bytes, "building again gives the same zip, byte for byte"
    good = built_files()
    assert all(name.startswith(f"{DOMAIN}/") for name in good), f"everything is inside {DOMAIN}/"
    assert not any("__pycache__" in name for name in good), "no __pycache__ in the zip"

    flat = {name.split("/", 1)[1]: data for name, data in good.items()}
    assert check_package.problems_in(make_zip("flat.zip", flat)) != [], f"files not inside {DOMAIN}/: refused"
    (TMP / "page.zip").write_text("<html>release page</html>")
    assert check_package.problems_in(TMP / "page.zip") != [], "a web page saved as .zip: refused"
    old = dict(good)
    manifest = json.loads(old[f"{DOMAIN}/manifest.json"])
    manifest["version"] = "0.0.1"
    old[f"{DOMAIN}/manifest.json"] = json.dumps(manifest)
    problems = check_package.problems_in(make_zip("old.zip", old))
    assert any("rebuild" in problem for problem in problems), "a zip of another version: refused"
    leftovers = {**good, f"{DOMAIN}/__pycache__/const.cpython-314.pyc": b"\0"}
    assert check_package.problems_in(make_zip("cache.zip", leftovers)) != [], "a zip with __pycache__ in it: refused"
    missing = {name: data for name, data in good.items() if name != f"{DOMAIN}/brand/icon.png"}
    assert check_package.problems_in(make_zip("noicon.zip", missing)) != [], "a zip without the icon: refused"
    unsafe = {**good, f"{DOMAIN}/../evil.py": b""}
    assert check_package.problems_in(make_zip("unsafe.zip", unsafe)) != [], "a path climbing out with ..: refused"
    wrong_domain = dict(good)
    manifest = json.loads(good[f"{DOMAIN}/manifest.json"])
    manifest["domain"] = "something_else"
    wrong_domain[f"{DOMAIN}/manifest.json"] = json.dumps(manifest)
    assert check_package.problems_in(make_zip("domain.zip", wrong_domain)) != [], (
        "a manifest for another domain: refused"
    )


# --- publish_gitea_release.py against a fake Gitea ------------------------------------------------------------
class FakeGitea(BaseHTTPRequestHandler):
    """Just enough of Gitea's release API: releases by tag, create, edit, delete and upload attachments."""

    releases = {}
    calls = []
    uploads = {}  # asset id -> (bytes, sent as "attachment", content type)
    next_id = 1

    def log_message(self, *args):
        """Keep the test's output to its results."""

    def reply(self, code, body=None):
        """Send a JSON reply."""
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self):
        """Every method: check the token, then act like Gitea's release endpoints."""
        base = "/api/v1/repos/owner/repo"
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        FakeGitea.calls.append((self.command, self.path, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "token secret":
            return self.reply(401, {"message": "token is required"})
        if not path.startswith(base):
            return self.reply(404, {"message": "not found"})
        path = path[len(base) :]
        if self.command == "GET" and path.startswith("/releases/tags/"):
            tag = path.rsplit("/", 1)[1]
            found = [release for release in FakeGitea.releases.values() if release["tag_name"] == tag]
            if found:
                return self.reply(200, found[0])
            return self.reply(404, {"message": "release not found"})
        if self.command == "POST" and path == "/releases":
            release = {**json.loads(body), "id": FakeGitea.next_id, "assets": []}
            FakeGitea.releases[release["id"]] = release
            FakeGitea.next_id += 1
            return self.reply(201, release)
        match = re.fullmatch(r"/releases/(\d+)(/assets(?:/(\d+))?)?", path)
        if not match or int(match[1]) not in FakeGitea.releases:
            return self.reply(404, {"message": "not found"})
        release = FakeGitea.releases[int(match[1])]
        if self.command == "PATCH" and not match[2]:
            release.update(json.loads(body))
            return self.reply(200, release)
        if self.command == "DELETE" and match[3]:
            release["assets"] = [asset for asset in release["assets"] if asset["id"] != int(match[3])]
            return self.reply(204)
        if self.command == "POST" and match[2] and not match[3]:
            boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
            part = body.split(b"--" + boundary)[1]
            head, content = part.split(b"\r\n\r\n", 1)
            name = self.path.split("name=")[1]
            asset = {"id": FakeGitea.next_id, "name": name}
            content_type = re.search(rb"Content-Type: ([^\r]+)", head)[1].decode()
            FakeGitea.uploads[asset["id"]] = (content[:-2], b'name="attachment"' in head, content_type)
            FakeGitea.next_id += 1
            release["assets"].append(asset)
            return self.reply(201, asset)
        return self.reply(405, {"message": "method not allowed"})

    do_GET = do_POST = do_PATCH = do_DELETE = handle_any


def test_publish(socket_enabled: None) -> None:
    """Create, update, refuse: the Gitea side of a release (against a fake Gitea on 127.0.0.1)."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGitea)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    gitea_url = f"http://127.0.0.1:{server.server_port}"
    files = [ROOT / "dist" / ZIP] + [ROOT / "dist" / name for _, name in build_package.EXTRA_COPIES]
    env = {**os.environ, "GITHUB_SERVER_URL": gitea_url, "GITHUB_REPOSITORY": "owner/repo", "RELEASE_TOKEN": "secret"}
    notes_script(f"v{VERSION}")
    notes = (TMP / "notes.md").read_text()

    def run_publish(title, extra_env=None, upload=files):
        command = [sys.executable, str(ROOT / "scripts" / "publish_gitea_release.py"), "v1.9.0", "abc123", title]
        command += [str(TMP / "notes.md")] + [str(path) for path in upload]
        return subprocess.run(command, env={**env, **(extra_env or {})}, capture_output=True, text=True)

    result = run_publish("V1.9.0")
    release = next(iter(FakeGitea.releases.values()), {})
    assert (
        result.returncode == 0
        and release.get("tag_name") == "v1.9.0"
        and release.get("target_commitish") == "abc123"
        and release.get("name") == "V1.9.0"
        and release.get("body") == notes
        and release.get("prerelease") is False
    ), (
        f"new release: created with its tag on the released commit, title and notes ({result.stdout.strip()!r} {result.stderr.strip()!r})"
    )
    uploaded = {asset["name"]: FakeGitea.uploads[asset["id"]] for asset in release.get("assets", [])}
    assert sorted(uploaded) == sorted(path.name for path in files) and all(
        uploaded[path.name][:2] == (path.read_bytes(), True) for path in files
    ), f'…and its files uploaded byte for byte, as Gitea\'s "attachment" field ({", ".join(sorted(uploaded))})'
    assert uploaded.get(ZIP, (None, None, ""))[2] == "application/zip", "the zip is sent as application/zip"
    assert all(auth == "token secret" for _, _, auth in FakeGitea.calls), "every call carries the token"

    result = run_publish("V1.9.0 again")
    assert (
        result.returncode == 0
        and len(FakeGitea.releases) == 1
        and release["name"] == "V1.9.0 again"
        and sorted(asset["name"] for asset in release["assets"]) == sorted(path.name for path in files)
    ), "run again for the same tag: the release is updated and its files replaced, not doubled"

    result = run_publish("V1.9.0", {"RELEASE_TOKEN": "wrong"})
    assert result.returncode != 0 and "401" in result.stderr, (
        f"a token Gitea refuses: stops with Gitea's answer ({result.stderr.strip()[:80]})"
    )
    result = run_publish(
        "V1.9.0 inside", {"GITHUB_SERVER_URL": "https://gitea.example.invalid", "GITEA_INTERNAL_URL": gitea_url}
    )
    assert result.returncode == 0 and release["name"] == "V1.9.0 inside", (
        "public address unreachable from the runner: GITEA_INTERNAL_URL is used instead"
    )
    result = run_publish("V1.9.0", {"RELEASE_TOKEN": ""})
    assert result.returncode != 0 and "RELEASE_TOKEN" in result.stderr, (
        "no token: stops and says which setting is missing"
    )
    result = run_publish("V1.9.0", upload=[])
    assert result.returncode != 0 and "Nothing to upload" in result.stderr, (
        "no files named: stops before touching Gitea"
    )
    server.shutdown()
    server.server_close()
    serving.join()


# --- plan_github_releases.py: which releases GitHub still needs, after a push from Gitea's mirror ---
def test_plan():
    """Missing and draft releases are planned oldest first; "Latest" goes only to the newest plain version."""
    plan = plan_github_releases.plan
    tags = ["v2026.11.9", "v2026.11.10", "v2026.11.10.2", "v2026.11.29", "v0.2.8", "latest", "v2026.11.29-R2"]
    releases = [{"tagName": "v2026.11.9", "isDraft": False}, {"tagName": "v2026.11.10", "isDraft": True}]
    planned, skipped = plan(tags, releases)
    assert [entry["tag"] for entry in planned] == ["v2026.11.10", "v2026.11.10.2", "v2026.11.29"] and not skipped, (
        "every date version tag without a published release (a draft counts as missing), oldest first by number; "
        "other tags (0.x.y, suffixes) ignored"
    )
    assert [entry["tag"] for entry in planned if entry["latest"]] == ["v2026.11.29"], (
        "only the newest version is Latest"
    )
    assert plan(["v2026.11.9"], [{"tagName": "v2026.11.9", "isDraft": False}]) == ([], []), (
        "every release published: nothing to do"
    )
    planned, _ = plan(["v2026.11.9", "v2026.11.10"], [{"tagName": "v2026.11.10", "isDraft": False}])
    assert planned == [{"tag": "v2026.11.9", "latest": False}], "an older version published late isn't made Latest"
    planned, skipped = plan(["v2026.1.1", "v2026.2.1"], [], buildable=lambda tag: tag != "v2026.1.1")
    assert skipped == ["v2026.1.1"] and [entry["tag"] for entry in planned] == ["v2026.2.1"], (
        "a tag without the scripts is left out"
    )

    # The script itself, in a real repository: a tag from before scripts/, then two releases, one published.
    repo = Path(tempfile.mkdtemp(dir=TMP))
    git = ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "old"], check=True)
    subprocess.run([*git, "tag", "v2026.1.1"], check=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "release_notes.py").write_text("")
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "scripts"], check=True)
    subprocess.run([*git, "tag", "v2026.2.1"], check=True)
    subprocess.run([*git, "tag", "v2026.2.1.2"], check=True)
    (repo / "releases.json").write_text(json.dumps([{"tagName": "v2026.2.1", "isDraft": False}]))
    outputs = repo / "outputs.txt"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "plan_github_releases.py"), "releases.json", str(outputs)],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0 and outputs.read_text() == 'releases=[{"tag": "v2026.2.1.2", "latest": true}]\n', (
        f"the script writes the plan to the step's outputs ({result.stderr.strip() or outputs.read_text().strip()})"
    )
    assert "::warning::v2026.1.1" in result.stdout, "…and warns, in the run's log, about the tag it can't build"


# --- workflows: every one turns telemetry off for the tools its jobs run (the project allows no telemetry) ---
NO_TELEMETRY = {
    "GH_TELEMETRY": "false",  # gh: usage telemetry
    "DO_NOT_TRACK": "1",  # the common opt-out other tools honour
    "GH_NO_UPDATE_NOTIFIER": "1",  # gh: asking GitHub whether a newer gh exists
    "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",  # gh: the same for its extensions
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",  # pip: asking PyPI whether a newer pip exists
}


def test_no_telemetry():
    """Every workflow's env: starts with GH_TELEMETRY and DO_NOT_TRACK, and turns off every update check too."""
    workflows = sorted([*ROOT.glob(".github/workflows/*.yml"), *ROOT.glob(".gitea/workflows/*.yml")])
    assert len(workflows) == 5, f"found the 5 workflows ({len(workflows)})"
    for path in workflows:
        text = path.read_text()
        # the workflow-level env: block, from "env:" at the start of a line to the next line that isn't indented
        block = re.search(r"^env:\n((?:[ #].*\n|\n)*)", text, re.M)
        env = block.group(1) if block else ""
        name = path.relative_to(ROOT)
        for variable, value in NO_TELEMETRY.items():
            assert re.search(rf'^  {variable}: "{value}"$', env, re.M) is not None, f"{name}: {variable} is {value}"
        settings = re.findall(r"^  (\w+):", env, re.M)
        assert settings[:2] == ["GH_TELEMETRY", "DO_NOT_TRACK"], f"{name}: env starts with the two telemetry lines"


# --- workflows: everything CI takes from outside the repository is pinned, so nothing drifts between runs ---
def test_pinned():
    workflows = sorted([*ROOT.glob(".github/workflows/*.yml"), *ROOT.glob(".gitea/workflows/*.yml")])
    for path in workflows:
        text = path.read_text()
        name = path.relative_to(ROOT)
        uses = re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)", text, re.M)
        loose = [action for action in uses if not re.search(r"@[0-9a-f]{40}$", action)]
        assert not loose, f"{name}: every action pinned to a commit SHA {loose or ''}"
        images = re.findall(r"^\s*image:\s*(\S+)", text, re.M)
        loose = [image for image in images if not re.search(r"@sha256:[0-9a-f]{64}$", image)]
        assert not loose, f"{name}: every container image pinned to a digest {loose or ''}"
        installs = re.findall(r"pip install[^\n]*", text)
        assert not installs, f"{name}: installs only through scripts/install.sh"
    requirements = (ROOT / "requirements-ci.txt").read_text()
    blocks = re.findall(r"^([\w-]+)==([\w.]+) \\\n((?:    --hash=sha256:[0-9a-f]{64}(?: \\)?\n)+)", requirements, re.M)
    pins = {name: version for name, version, _ in blocks}
    listed = re.findall(r"^[\w-]+", requirements, re.M)
    assert len(blocks) == len(listed) == len(pins), (
        f"requirements-ci.txt pins each package once, with hashes ({listed})"
    )
    assert list(pins) == [
        "ruff",
        "mypy",
        "mypy-extensions",
        "typing-extensions",
        "pathspec",
        "librt",
        "ast-serialize",
    ], f"requirements-ci.txt holds ruff, and mypy with what it installs ({pins})"
    install = (ROOT / "scripts" / "install.sh").read_text()
    assert "pip install --require-hashes --only-binary=:all: -r requirements-ci.txt" in install
    tests = (ROOT / "requirements_test.txt").read_text()
    test_pins = dict(re.findall(r"^([\w-]+)==(\S+)$", tests, re.M))
    listed = re.findall(r"^[\w-]+", tests, re.M)
    assert len(test_pins) == len(listed), f"requirements_test.txt pins every package exactly ({listed})"
    assert "pytest-homeassistant-custom-component" in test_pins
    types = (ROOT / "requirements_types.txt").read_text()
    assert re.findall(r"^[\w-]+", types, re.M) == ["homeassistant"], "mypy checks against Home Assistant alone"
    assert re.search(r"^homeassistant==\d{4}\.\d+\.\d+$", types, re.M), "pinned exactly"
    manifest = json.loads((ROOT / "custom_components/ipmi/manifest.json").read_text())
    # The integration talks IPMI itself (rmcp.py), so it needs nothing Home Assistant doesn't already have: that's
    # what the quality scale's async-dependency rule asks of an integration with no asyncio library to use.
    assert manifest["requirements"] == [], f"no requirements ({manifest['requirements']})"


# --- workflows: bash everywhere, Gitea uses no actions, and pull requests never run actions/checkout ---------
def test_workflows():
    """The rules in CONTRIBUTING.md's Releasing section that keep the two forges running the same code."""
    for path in [*ROOT.glob(".github/workflows/*.yml"), *ROOT.glob(".gitea/workflows/*.yml")]:
        text = path.read_text()
        name = path.relative_to(ROOT)
        assert "\ndefaults:\n  run:\n    shell: bash\n" in text, f"{name}: bash is the default shell"
        assert re.search(r"^permissions:", text, re.M), f"{name}: declares its permissions"
        if path.parent.parent.name == ".gitea":
            assert "uses:" not in text, f"{name}: no actions on Gitea"
        if re.search(r"^  pull_request:", text, re.M):
            assert "uses: actions/checkout" not in text, f"{name}: runs on pull requests, so fetches with plain git"
        for checkout in re.findall(r"uses: actions/checkout@[^\n]*\n((?:        [^\n]*\n)*)", text):
            assert "persist-credentials: false" in checkout, f"{name}: checkout keeps no token"
    for script in ROOT.glob("scripts/*.sh"):
        lines = script.read_text().splitlines()
        assert lines[0] == "#!/usr/bin/env bash" and "set -euo pipefail" in lines, script.name
        assert script.stat().st_mode & 0o111, f"{script.name} is executable"


# --- the quality scale: every rule accounted for, and the manifest claims the tier they add up to ----------------
QUALITY_RULES = {
    "bronze": (
        "action-setup appropriate-polling brands common-modules config-flow config-flow-test-coverage "
        "dependency-transparency docs-actions docs-conditions docs-high-level-description "
        "docs-installation-instructions docs-removal-instructions docs-triggers entity-event-setup entity-unique-id "
        "has-entity-name runtime-data test-before-configure test-before-setup unique-config-entry"
    ),
    "silver": (
        "action-exceptions config-entry-unloading docs-configuration-parameters docs-installation-parameters "
        "entity-unavailable integration-owner log-when-unavailable parallel-updates reauthentication-flow test-coverage"
    ),
    "gold": (
        "devices diagnostics discovery discovery-update-info docs-data-update docs-examples docs-known-limitations "
        "docs-supported-devices docs-supported-functions docs-troubleshooting docs-use-cases dynamic-devices "
        "entity-category entity-device-class entity-disabled-by-default entity-translations exception-translations "
        "icon-translations reconfiguration-flow repair-issues stale-devices"
    ),
    "platinum": "async-dependency inject-websession strict-typing",
}


def test_quality_scale():
    """quality_scale.yaml lists every rule (as of Home Assistant 2026.12's hassfest), each done or exempt with a
    reason, and strict typing has no exemption, so the manifest can claim platinum."""
    import yaml  # noqa: PLC0415  (Home Assistant's dependency; only this test reads YAML)

    rules = yaml.safe_load((ROOT / "custom_components/ipmi/quality_scale.yaml").read_text())["rules"]
    expected = {rule for names in QUALITY_RULES.values() for rule in names.split()}
    assert set(rules) == expected, f"every rule, no others {sorted(set(rules) ^ expected)}"
    for rule, status in rules.items():
        if isinstance(status, dict):
            assert status["status"] == "exempt" and status.get("comment"), f"{rule}: exempt, with the reason"
        else:
            assert status == "done", f"{rule}: done"
    assert rules["strict-typing"] == "done"
    manifest = json.loads((ROOT / "custom_components/ipmi/manifest.json").read_text())
    assert manifest["quality_scale"] == "platinum"
