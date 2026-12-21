"""scripts/pin_updates.py on hand-written registry answers: which release is proposed, and when
nothing is. No test reaches a registry."""

import datetime
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import pin_updates  # noqa: E402

Pin = pin_updates.Pin
Release = pin_updates.Release
RegistryError = pin_updates.RegistryError

NOW = datetime.datetime(2026, 12, 21, 12, 0, tzinfo=datetime.UTC)
DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64


def days_ago(days: int, seconds: int = 0) -> datetime.datetime:
    return NOW - datetime.timedelta(days=days, seconds=seconds)


def pypi_file(sha256: str, uploaded: str, packagetype: str = "bdist_wheel", yanked: bool = False) -> dict:
    return {
        "packagetype": packagetype,
        "upload_time_iso_8601": uploaded,
        "digests": {"sha256": sha256},
        "yanked": yanked,
    }


@pytest.mark.oracle("property")
def test_a_release_is_proposed_from_its_seventh_day():
    """The 7-day rule (ADR-0026; .github/dependabot.yml `cooldown: default-days: 7`): a release
    published 7 days ago to the second is proposed, one second less is not, 6 days is not."""
    seven_days = Release("2.0.0", days_ago(7))
    one_second_short = Release("2.0.0", days_ago(7, seconds=-1))
    six_days = Release("2.0.0", days_ago(6))
    assert pin_updates.proposed_release([seven_days], NOW) == seven_days
    assert pin_updates.proposed_release([one_second_short], NOW) is None
    assert pin_updates.proposed_release([six_days], NOW) is None


@pytest.mark.oracle("property")
def test_the_newest_release_old_enough_is_the_proposal_not_the_newest():
    """ADR-0026: "the newest release at least 7 days old". 1.10.0 (30 days) is above 1.9.0
    (60 days) as numbers, not as text; 1.11.0 (2 days) is too recent."""
    releases = [Release("1.9.0", days_ago(60)), Release("1.11.0", days_ago(2)), Release("1.10.0", days_ago(30))]
    assert pin_updates.proposed_release(releases, NOW).version == "1.10.0"


@pytest.mark.oracle("property")
@pytest.mark.parametrize("version", ["2.0.0rc1", "2.0.0b2", "2.0.0.dev1", "2.0.0-labs", "2.0.0+local", "v2.0.0", ""])
def test_a_pre_release_is_never_proposed(version):
    """The maintainer's rule: no pre-release. Only digits separated by dots are a stable version,
    however old the release is."""
    assert not pin_updates.is_stable_version(version)
    assert pin_updates.proposed_release([Release(version, days_ago(400))], NOW) is None


@pytest.mark.oracle("property")
def test_the_frontend_stays_on_its_major_line():
    """ADR-0026: the frontend is the newest `1.x` release. With the major given, 2.0.0 is not
    proposed; without it (a package) it is."""
    releases = [Release("1.29.0", days_ago(40)), Release("2.0.0", days_ago(30))]
    assert pin_updates.proposed_release(releases, NOW, major=1).version == "1.29.0"
    assert pin_updates.proposed_release(releases, NOW).version == "2.0.0"


@pytest.mark.oracle("property")
def test_a_pin_is_behind_only_a_version_above_its_own():
    """A proposal is a version above the pinned one: the same version, an older one (the pin is
    younger than 7 days) and no proposal at all leave the pin as it is."""
    pin = Pin("hatchling", "1.33.0", (DIGEST_A,), ("pyproject.toml",))
    assert pin_updates.is_behind(pin, Release("1.33.1", days_ago(8)))
    assert pin_updates.is_behind(pin, Release("1.100.0", days_ago(8)))
    assert not pin_updates.is_behind(pin, Release("1.33.0", days_ago(8)))
    assert not pin_updates.is_behind(pin, Release("1.32.9", days_ago(8)))
    assert not pin_updates.is_behind(pin, None)


@pytest.mark.oracle("property")
def test_the_pins_are_read_from_the_tree_as_adr_0026_writes_them():
    """ADR-0026: `# syntax=docker/dockerfile:<x.y.z>@sha256:<digest>` on the first line; build
    constraints as `{ requirement = "name==version", hashes = ["sha256:<wheel>"] }`. A Dockerfile
    without the line names no frontend; another form is an error, not "up to date"."""
    line = f"# syntax=docker/dockerfile:1.29.0@{DIGEST_A}\n#\nFROM scratch\n"
    older = f"# syntax=docker/dockerfile:1.28.0@{DIGEST_B}\nFROM scratch\n"
    dockerfiles = {
        "Dockerfile": line,
        "deploy/caddy/Dockerfile": line,
        "old/Dockerfile": older,
        "ci/Dockerfile": "FROM x\n",
    }
    assert pin_updates.frontend_pins(dockerfiles) == [
        Pin("docker/dockerfile", "1.29.0", (DIGEST_A,), ("Dockerfile", "deploy/caddy/Dockerfile")),
        Pin("docker/dockerfile", "1.28.0", (DIGEST_B,), ("old/Dockerfile",)),
    ]
    with pytest.raises(pin_updates.PinError):
        pin_updates.frontend_pins({"Dockerfile": "# syntax=docker/dockerfile:1.7\nFROM scratch\n"})
    pyproject = (
        f'[tool.uv]\nbuild-constraint-dependencies = [{{ requirement = "pluggy==1.7.0", hashes = ["{DIGEST_A}"] }}]\n'
    )
    assert pin_updates.build_pins(pyproject) == [Pin("pluggy", "1.7.0", (DIGEST_A,), ("pyproject.toml",))]
    for loose in ('"pluggy==1.7.0"', '{ requirement = "pluggy>=1.7.0", hashes = ["' + DIGEST_A + '"] }'):
        with pytest.raises(pin_updates.PinError):
            pin_updates.build_pins(f"[tool.uv]\nbuild-constraint-dependencies = [{loose}]\n")


@pytest.mark.oracle("property")
def test_pypi_releases_keep_stable_wheels_with_their_sha256():
    """ADR-0026: the sha256 pinned is that of the wheel. From a pypi.org answer: the wheel's hash
    (not the sdist's), the date of the last upload; a pre-release, a yanked release and a release
    without a wheel are left out."""
    document = {
        "releases": {
            "1.0.0": [
                pypi_file("c" * 64, "2026-01-01T00:00:00Z", packagetype="sdist"),
                pypi_file("a" * 64, "2026-01-02T08:30:00.123456Z"),
            ],
            "1.1.0rc1": [pypi_file("b" * 64, "2026-02-01T00:00:00Z")],
            "1.1.0": [pypi_file("b" * 64, "2026-03-01T00:00:00Z", yanked=True)],
            "1.2.0": [pypi_file("b" * 64, "2026-04-01T00:00:00Z", packagetype="sdist")],
        }
    }
    uploaded = datetime.datetime(2026, 1, 2, 8, 30, 0, 123456, tzinfo=datetime.UTC)
    assert pin_updates.pypi_releases(document) == [Release("1.0.0", uploaded, (DIGEST_A,))]


@pytest.mark.oracle("property")
def test_docker_hub_releases_are_the_x_y_z_tags_only():
    """ADR-0026: the frontend is an `x.y.z` tag of docker/dockerfile on Docker Hub. The moving
    tags (`1`, `1.29`, `latest`), the `-labs` builds and a release candidate are not releases."""
    names = ["latest", "1", "1.29", "1.29.0-labs", "1.29.0", "1.30.0-rc1", "labs", "1.28.0"]
    page = {"results": [{"name": name, "tag_last_pushed": "2026-11-11T21:41:20.385135Z"} for name in names]}
    assert [release.version for release in pin_updates.docker_hub_releases(page)] == ["1.29.0", "1.28.0"]


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "sha256",
    ["a" * 63, "A" * 64, "a" * 64 + "\n- [x](http://example.invalid)", "$(id)", "", None],
)
def test_a_malformed_digest_from_a_registry_is_refused(sha256):
    """What a registry answers is untrusted text (CWE-20): a digest that is not `sha256:` and 64
    lower-case hexadecimal digits stops the check instead of being printed."""
    document = {"releases": {"1.0.0": [pypi_file(sha256, "2026-01-02T00:00:00Z")]}}
    with pytest.raises(RegistryError):
        pin_updates.pypi_releases(document)
    assert not pin_updates.is_digest(sha256)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "answer",
    [None, [], {}, {"releases": []}, {"releases": {"1.0.0": "files"}}, {"releases": {"1.0.0": ["file"]}}],
)
def test_an_unexpected_answer_from_a_registry_is_refused(answer):
    """An answer without the expected shape is an error (exit 2), never an empty list of releases,
    which would read as "up to date"."""
    with pytest.raises(RegistryError):
        pin_updates.pypi_releases(answer)
    with pytest.raises(RegistryError):
        pin_updates.docker_hub_releases(answer)


@pytest.mark.oracle("property")
def test_a_malformed_version_or_date_from_a_registry_is_never_printed():
    """Untrusted text (CWE-20): a version that is not digits and dots is not a release, and a
    date that is not ISO 8601 stops the check."""
    hostile = "1.0.0 | [click](http://example.invalid)"
    document = {"releases": {hostile: [pypi_file("a" * 64, "2026-01-02T00:00:00Z")]}}
    assert pin_updates.pypi_releases(document) == []
    page = {"results": [{"name": hostile, "tag_last_pushed": "2026-01-02T00:00:00Z"}]}
    assert pin_updates.docker_hub_releases(page) == []
    with pytest.raises(RegistryError):
        pin_updates.docker_hub_releases({"results": [{"name": "1.2.3", "tag_last_pushed": "yesterday"}]})


@pytest.mark.oracle("property")
def test_only_https_is_read():
    """SECURITY.md, pinned supply chain: the registries are read over HTTPS only; any other scheme
    is refused before a connection is made."""
    for url in ("http://pypi.org/pypi/pluggy/json", "file:///etc/passwd", "ftp://pypi.org/x"):
        with pytest.raises(RegistryError):
            pin_updates._read_https(url)


TREE = (
    [Pin("docker/dockerfile", "1.29.0", (DIGEST_A,), ("Dockerfile", "deploy/caddy/Dockerfile"))],
    [
        Pin("hatchling", "1.33.0", (DIGEST_A,), ("pyproject.toml",)),
        Pin("pluggy", "1.7.0", (DIGEST_A,), ("pyproject.toml",)),
    ],
)


class _FixedNow(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def _registries(monkeypatch, frontends, packages, digest=DIGEST_B):
    """Replace the tree, the clock and the three network functions of the script by hand-written values."""
    monkeypatch.setattr(pin_updates, "tree_pins", lambda root: TREE)
    monkeypatch.setattr(pin_updates, "published_frontends", lambda: frontends)
    monkeypatch.setattr(pin_updates, "published_packages", lambda name: packages)
    monkeypatch.setattr(pin_updates, "frontend_digest", lambda version: digest)
    monkeypatch.setattr(pin_updates.datetime, "datetime", _FixedNow)


@pytest.mark.oracle("property")
def test_exit_0_when_no_pin_is_behind(monkeypatch, capsys):
    """Exit codes of the script (ADR-0026): 0 and no proposal when the registries hold the pinned
    versions and, above them, only a release 6 days old."""
    frontends = [Release("1.29.0", days_ago(40)), Release("1.30.0", days_ago(6))]
    packages = [Release("1.7.0", days_ago(40), (DIGEST_A,)), Release("1.34.0", days_ago(6), (DIGEST_B,))]
    _registries(monkeypatch, frontends, packages)
    assert pin_updates.main([]) == 0
    assert capsys.readouterr().out == "No pin is behind.\n"


@pytest.mark.oracle("property")
def test_exit_1_and_one_line_per_pin_behind_with_the_sha256_to_paste(monkeypatch, capsys):
    """Exit 1 when a pin is behind (ADR-0026). Frontend 1.29.0: 1.30.0 (8 days) is proposed, not
    2.0.0 (another major line). hatchling 1.33.0 and pluggy 1.7.0: 1.34.0 (7 days) is proposed,
    not 1.35.0 (6 days). Three lines, each with the proposed sha256; the same in the issue body."""
    frontends = [Release("1.30.0", days_ago(8)), Release("2.0.0", days_ago(8))]
    packages = [Release("1.34.0", days_ago(7), (DIGEST_B,)), Release("1.35.0", days_ago(6), (DIGEST_A,))]
    _registries(monkeypatch, frontends, packages, digest=DIGEST_B)
    assert pin_updates.main([]) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"docker/dockerfile: 1.29.0 -> 1.30.0 (published 2026-12-13) {DIGEST_B} [Dockerfile, deploy/caddy/Dockerfile]",
        f"hatchling: 1.33.0 -> 1.34.0 (published 2026-12-14) {DIGEST_B} [pyproject.toml]",
        f"pluggy: 1.7.0 -> 1.34.0 (published 2026-12-14) {DIGEST_B} [pyproject.toml]",
    ]
    assert pin_updates.main(["--markdown"]) == 1
    body = capsys.readouterr().out
    assert f"| docker/dockerfile | 1.29.0 | 1.30.0 | 2026-12-13 | `{DIGEST_B}` |" in body
    assert f"| hatchling | 1.33.0 | 1.34.0 | 2026-12-14 | `{DIGEST_B}` | `pyproject.toml` |" in body
    assert "1.35.0" not in body and "2.0.0" not in body and DIGEST_A not in body


@pytest.mark.oracle("property")
@pytest.mark.parametrize("failing", ["published_frontends", "published_packages", "frontend_digest"])
def test_exit_2_when_a_registry_is_not_read(monkeypatch, capsys, failing):
    """A network failure reads neither as "up to date" nor as "behind": exit 2, nothing on
    standard output (the body of the issue), the reason on standard error."""

    def unreachable(*_arguments):
        raise RegistryError("registry.invalid did not answer (TimeoutError)")

    _registries(monkeypatch, [Release("1.30.0", days_ago(8))], [Release("1.34.0", days_ago(8), (DIGEST_B,))])
    monkeypatch.setattr(pin_updates, failing, unreachable)
    assert pin_updates.main(["--markdown"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "pins not compared" in captured.err


@pytest.mark.oracle("property")
def test_exit_2_when_the_connection_itself_fails(monkeypatch, capsys):
    """The same with the failure at the lowest level: the opener raises, every function above it
    turns that into exit 2. The opener is replaced: no connection is attempted."""

    class _NoNetwork:
        def open(self, request, timeout):
            assert request.full_url.startswith("https://") and timeout == pin_updates.TIMEOUT_S
            raise TimeoutError("timed out")

    monkeypatch.setattr(pin_updates, "_https_opener", _NoNetwork)
    assert pin_updates.main([]) == 2
    assert "did not answer (TimeoutError)" in capsys.readouterr().err
