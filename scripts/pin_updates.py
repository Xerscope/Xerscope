"""The two pins Dependabot does not read, compared with what their registries publish (ADR-0026).

    python3 scripts/pin_updates.py [--markdown]

Read from the tree: the `# syntax=docker/dockerfile:<x.y.z>@sha256:<digest>` line of every tracked
Dockerfile, and `[tool.uv] build-constraint-dependencies` of pyproject.toml. Asked to the
registries: the releases of each package (pypi.org) and of the frontend (Docker Hub).

The proposal for a pin is the newest stable release published at least COOLDOWN_DAYS days ago, the
rule Dependabot follows for the other pins (.github/dependabot.yml, `cooldown`); for the frontend,
of the major line already pinned. One line per pin that is behind: name, pinned version ->
proposed version, publication date, the sha256 to paste. Nothing is written to the tree: the
maintainer makes the bump.

Exit code: 0 no pin is behind; 1 at least one is; 2 the check could not be made (a registry did
not answer or answered something unexpected, or a pin of the tree could not be read). What a
registry answers is text from outside: a version or a digest is printed only when it has the
expected form. Standard library only: the workflow pins.yml runs it without installing the project.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).parents[1]
COOLDOWN_DAYS = 7  # as `cooldown: default-days` of .github/dependabot.yml
FRONTEND = "docker/dockerfile"
TIMEOUT_S = 30
MAX_ANSWER_BYTES = 20_000_000
MAX_TAG_PAGES = 20  # of 100 tags each

STABLE_VERSION = re.compile(r"\d+(\.\d+)*")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
PACKAGE_NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?")
SYNTAX_LINE = re.compile(r"#\s*syntax\s*=.*", re.IGNORECASE)
PINNED_SYNTAX_LINE = re.compile(rf"# syntax={FRONTEND}:(\d+\.\d+\.\d+)@(sha256:[0-9a-f]{{64}})")
PINNED_REQUIREMENT = re.compile(r"([A-Za-z0-9._-]+)==(\d+(?:\.\d+)*)")


class RegistryError(Exception):
    """A registry did not answer, or answered something this script does not take."""


class PinError(Exception):
    """A pin of the tree does not have the form ADR-0026 gives it."""


@dataclass(frozen=True)
class Pin:
    """What the tree pins: a name, one version, its sha256 and the files that hold it."""

    name: str
    version: str
    digests: tuple[str, ...]
    files: tuple[str, ...]


@dataclass(frozen=True)
class Release:
    """What a registry publishes: one version, when, and its sha256 when the registry gave them."""

    version: str
    published: datetime.datetime
    digests: tuple[str, ...] = ()


@dataclass(frozen=True)
class Update:
    """A pin that is behind and the release proposed for it."""

    pin: Pin
    release: Release


# --- the rule: pure functions, the date is passed in -------------------------------------------


def is_stable_version(text: object) -> bool:
    """Whether ``text`` is digits separated by dots: no pre-release, no suffix, nothing else."""
    return isinstance(text, str) and STABLE_VERSION.fullmatch(text) is not None


def is_digest(text: object) -> bool:
    """Whether ``text`` is `sha256:` followed by 64 lower-case hexadecimal digits."""
    return isinstance(text, str) and DIGEST.fullmatch(text) is not None


def version_key(version: str) -> tuple[int, ...]:
    """The numbers of a stable version, to compare two of them: "1.10.0" -> (1, 10, 0)."""
    return tuple(int(part) for part in version.split("."))


def is_old_enough(release: Release, now: datetime.datetime) -> bool:
    """Whether ``release`` was published COOLDOWN_DAYS days before ``now`` or earlier."""
    return now - release.published >= datetime.timedelta(days=COOLDOWN_DAYS)


def can_be_proposed(release: Release, now: datetime.datetime, major: int | None) -> bool:
    """Whether ``release`` is stable, old enough and, when ``major`` is given, of that major line."""
    if not is_stable_version(release.version):
        return False
    if major is not None and version_key(release.version)[0] != major:
        return False
    return is_old_enough(release, now)


def proposed_release(releases: list[Release], now: datetime.datetime, major: int | None = None) -> Release | None:
    """The newest release of ``releases`` that can be proposed at ``now``, or None when there is none."""
    candidates = [release for release in releases if can_be_proposed(release, now, major)]
    if not candidates:
        return None
    return max(candidates, key=lambda release: version_key(release.version))


def is_behind(pin: Pin, release: Release | None) -> bool:
    """Whether ``release`` is a version above the one ``pin`` holds."""
    return release is not None and version_key(release.version) > version_key(pin.version)


# --- the pins of the tree ------------------------------------------------------------------------


def frontend_pins(dockerfiles: dict[str, str]) -> list[Pin]:
    """One pin per frontend version named by the `# syntax=` lines of ``dockerfiles`` {path: text}.

    A Dockerfile without such a line names no frontend. A line of another form raises PinError.
    """
    files_of: dict[tuple[str, str], list[str]] = {}
    for path, text in sorted(dockerfiles.items()):
        first_line = text.split("\n", 1)[0].strip()
        if not SYNTAX_LINE.fullmatch(first_line):
            continue
        pinned = PINNED_SYNTAX_LINE.fullmatch(first_line)
        if pinned is None:
            raise PinError(f"{path}: the syntax line is not {FRONTEND}:<x.y.z>@sha256:<digest>")
        files_of.setdefault((pinned.group(1), pinned.group(2)), []).append(path)
    return [Pin(FRONTEND, version, (digest,), tuple(files)) for (version, digest), files in files_of.items()]


def build_pins(pyproject_text: str) -> list[Pin]:
    """One pin per entry of `[tool.uv] build-constraint-dependencies` in ``pyproject_text``.

    An entry that is not `{ requirement = "name==version", hashes = ["sha256:..."] }` raises PinError.
    """
    project = tomllib.loads(pyproject_text)
    constraints = project.get("tool", {}).get("uv", {}).get("build-constraint-dependencies", [])
    return [_build_pin(constraint) for constraint in constraints]


def _build_pin(constraint: object) -> Pin:
    """The pin one build constraint states, or PinError when it is not exact with its hashes."""
    if not isinstance(constraint, dict):
        raise PinError(f"pyproject.toml: build constraint without hashes: {constraint!r}")
    requirement = PINNED_REQUIREMENT.fullmatch(str(constraint.get("requirement", "")))
    hashes = constraint.get("hashes") or []
    if requirement is None or not hashes or not all(is_digest(digest) for digest in hashes):
        raise PinError(f"pyproject.toml: build constraint not `name==version` with sha256: {constraint!r}")
    return Pin(requirement.group(1), requirement.group(2), tuple(hashes), ("pyproject.toml",))


def tracked_dockerfiles(root: Path) -> dict[str, str]:
    """{path: text} of every file git tracks under ``root`` whose name starts with `Dockerfile`."""
    listing = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True)
    paths = [path for path in listing.stdout.splitlines() if Path(path).name.startswith("Dockerfile")]
    return {path: (root / path).read_text(encoding="utf-8") for path in paths}


def tree_pins(root: Path) -> tuple[list[Pin], list[Pin]]:
    """The frontend pins and the build pins of the tree at ``root``; PinError when either is absent."""
    frontends = frontend_pins(tracked_dockerfiles(root))
    builds = build_pins((root / "pyproject.toml").read_text(encoding="utf-8"))
    if not frontends or not builds:
        raise PinError("no `# syntax=` line or no build constraint found: nothing to compare")
    return frontends, builds


# --- what a registry answered, read as untrusted text ------------------------------------------


def _published(text: object) -> datetime.datetime:
    """The UTC date and time ``text`` states in ISO 8601, or RegistryError."""
    try:
        moment = datetime.datetime.fromisoformat(str(text))
    except ValueError as error:
        raise RegistryError("a publication date is not ISO 8601") from error
    if moment.tzinfo is None:
        return moment.replace(tzinfo=datetime.UTC)
    return moment


def pypi_releases(document: object) -> list[Release]:
    """The stable releases of a pypi.org JSON answer that have a wheel, with the sha256 of each wheel.

    A version that is not digits and dots is a pre-release or not a version: left out, as is a
    yanked release. The date is that of the last file uploaded. A wheel whose sha256 does not have
    the form of one raises RegistryError.
    """
    files_of = document.get("releases") if isinstance(document, dict) else None
    if not isinstance(files_of, dict):
        raise RegistryError("pypi.org: no `releases` in the answer")
    releases = []
    for version, files in files_of.items():
        if is_stable_version(version) and _has_wheel(files):
            releases.append(_pypi_release(version, files))
    return releases


def _has_wheel(files: object) -> bool:
    """Whether ``files`` is a list of files, none yanked, with at least one wheel."""
    if not isinstance(files, list) or not all(isinstance(file, dict) for file in files):
        raise RegistryError("pypi.org: the files of a release are not a list")
    if any(file.get("yanked") for file in files):
        return False
    return any(file.get("packagetype") == "bdist_wheel" for file in files)


def _pypi_release(version: str, files: list[dict]) -> Release:
    """The release ``version`` with the sha256 of its wheels and the date of its last upload."""
    wheels = [file for file in files if file.get("packagetype") == "bdist_wheel"]
    digests = tuple(sorted("sha256:" + str(wheel.get("digests", {}).get("sha256")) for wheel in wheels))
    if not all(is_digest(digest) for digest in digests):
        raise RegistryError(f"pypi.org: a wheel of {version} has no sha256 of 64 hexadecimal digits")
    published = max(_published(file.get("upload_time_iso_8601")) for file in files)
    return Release(version, published, digests)


def docker_hub_releases(page: object) -> list[Release]:
    """The `x.y.z` tags of one page of Docker Hub's tag list, each with the date it was last pushed.

    Any other tag (`1`, `1.29`, `1.29.0-labs`, `latest`, a release candidate) is left out.
    """
    tags = page.get("results") if isinstance(page, dict) else None
    if not isinstance(tags, list) or not all(isinstance(tag, dict) for tag in tags):
        raise RegistryError("hub.docker.com: no `results` in the answer")
    releases = []
    for tag in tags:
        name = tag.get("name")
        if is_stable_version(name) and name.count(".") == 2:  # x.y.z
            releases.append(Release(name, _published(tag.get("tag_last_pushed"))))
    return releases


# --- the network: HTTPS only, a timeout, no redirection followed -------------------------------


def _https_opener() -> urllib.request.OpenerDirector:
    """An opener that speaks HTTPS and nothing else (no http:, file: or ftp:) and follows no redirection."""
    opener = urllib.request.OpenerDirector()
    opener.add_handler(urllib.request.ProxyHandler())  # the proxy of the environment, when there is one
    opener.add_handler(urllib.request.HTTPSHandler())
    opener.add_handler(urllib.request.HTTPDefaultErrorHandler())
    opener.add_handler(urllib.request.HTTPErrorProcessor())
    return opener


def _read_https(url: str, headers: dict[str, str] | None = None, method: str = "GET") -> tuple[dict[str, str], bytes]:
    """The headers (lower-case names) and the body ``url`` answers with, or RegistryError."""
    if not url.startswith("https://"):
        raise RegistryError("only https:// is read")
    host = url.split("/")[2]
    request = urllib.request.Request(url, headers=headers or {}, method=method)
    try:
        with _https_opener().open(request, timeout=TIMEOUT_S) as answer:
            body = answer.read(MAX_ANSWER_BYTES + 1)
            answered = {name.lower(): value for name, value in answer.headers.items()}
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise RegistryError(f"{host} did not answer ({type(error).__name__})") from error
    if len(body) > MAX_ANSWER_BYTES:
        raise RegistryError(f"{host} answered more than {MAX_ANSWER_BYTES} bytes")
    return answered, body


def _read_json(url: str) -> object:
    """The JSON document ``url`` answers with, or RegistryError."""
    _, body = _read_https(url, {"Accept": "application/json"})
    try:
        return json.loads(body)
    except ValueError as error:
        raise RegistryError(f"{url.split('/')[2]} did not answer JSON") from error


def published_packages(name: str) -> list[Release]:
    """The stable releases pypi.org lists for the package ``name``."""
    if not PACKAGE_NAME.fullmatch(name):
        raise PinError(f"not a package name: {name!r}")
    normalised = re.sub(r"[-_.]+", "-", name).lower()  # PEP 503: the name pypi.org answers under
    return pypi_releases(_read_json(f"https://pypi.org/pypi/{normalised}/json"))


def published_frontends() -> list[Release]:
    """The `x.y.z` tags Docker Hub lists for docker/dockerfile, each with the date it was pushed."""
    releases = []
    for page_number in range(1, MAX_TAG_PAGES + 1):
        url = f"https://hub.docker.com/v2/repositories/{FRONTEND}/tags?page_size=100&page={page_number}"
        page = _read_json(url)
        releases += docker_hub_releases(page)
        if not page.get("next"):
            return releases
    raise RegistryError(f"hub.docker.com: more than {MAX_TAG_PAGES} pages of tags")


def frontend_digest(version: str) -> str:
    """The sha256 of the image index registry-1.docker.io serves for docker/dockerfile:``version``."""
    token_url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{FRONTEND}:pull"
    token_answer = _read_json(token_url)
    token = token_answer.get("token") if isinstance(token_answer, dict) else None
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
        raise RegistryError("auth.docker.io: no token in the answer")
    accepted = "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json"
    headers, _ = _read_https(
        f"https://registry-1.docker.io/v2/{FRONTEND}/manifests/{version}",
        {"Authorization": f"Bearer {token}", "Accept": accepted},
        method="HEAD",
    )
    digest = headers.get("docker-content-digest")
    if not is_digest(digest):
        raise RegistryError(f"registry-1.docker.io: no sha256 digest for the tag {version}")
    return digest


# --- the comparison and its report -------------------------------------------------------------


def frontend_updates(pins: list[Pin], now: datetime.datetime) -> list[Update]:
    """The frontend pins that are behind, each with the proposed release and its index digest."""
    releases = published_frontends()
    updates = []
    for pin in pins:
        release = proposed_release(releases, now, major=version_key(pin.version)[0])
        if is_behind(pin, release):
            with_digest = Release(release.version, release.published, (frontend_digest(release.version),))
            updates.append(Update(pin, with_digest))
    return updates


def build_updates(pins: list[Pin], now: datetime.datetime) -> list[Update]:
    """The build pins that are behind, each with the proposed release and the sha256 of its wheels."""
    updates = []
    for pin in pins:
        release = proposed_release(published_packages(pin.name), now)
        if is_behind(pin, release):
            updates.append(Update(pin, release))
    return updates


def text_report(updates: list[Update]) -> str:
    """One line per update: name, pinned -> proposed, publication date, sha256, files."""
    if not updates:
        return "No pin is behind."
    return "\n".join(_text_line(update) for update in updates)


def _text_line(update: Update) -> str:
    pin, release = update.pin, update.release
    return (
        f"{pin.name}: {pin.version} -> {release.version} (published {release.published.date().isoformat()}) "
        f"{' '.join(release.digests)} [{', '.join(pin.files)}]"
    )


def markdown_report(updates: list[Update]) -> str:
    """The same as ``text_report``, as the body of an issue: a table and where the procedure is."""
    if not updates:
        return "No pin is behind."
    lines = [
        f"A newer release, published at least {COOLDOWN_DAYS} days ago, exists for these pins. Nothing was",
        "changed: the bump is made by hand (ADR-0026, `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md`).",
        "",
        "| Pin | Pinned | Proposed | Published | sha256 to paste | In |",
        "|---|---|---|---|---|---|",
    ]
    for update in updates:
        pin, release = update.pin, update.release
        digests = "<br>".join(f"`{digest}`" for digest in release.digests)
        files = ", ".join(f"`{path}`" for path in pin.files)
        published = release.published.date().isoformat()
        lines.append(f"| {pin.name} | {pin.version} | {release.version} | {published} | {digests} | {files} |")
    lines += ["", "Check each sha256 against its registry before pasting it; this issue closes when no pin is behind."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Print the pins that are behind; return 0 (none), 1 (some) or 2 (the check could not be made)."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--markdown", action="store_true", help="print the report as the body of an issue")
    args = parser.parse_args(argv)
    now = datetime.datetime.now(datetime.UTC)
    try:
        frontends, builds = tree_pins(ROOT)
        updates = frontend_updates(frontends, now) + build_updates(builds, now)
    except (RegistryError, PinError) as error:
        print(f"pins not compared: {error}", file=sys.stderr)
        return 2
    print(markdown_report(updates) if args.markdown else text_report(updates))
    return 1 if updates else 0


if __name__ == "__main__":
    sys.exit(main())
