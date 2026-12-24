"""The copy of the logs on another machine (deploy/compose.logs.yaml, docs/deploy.md §12; OWASP ASVS 5.0.0 16.4.3).

The transfer itself runs in the signed-in workflow; here, what a later edit of the files could undo in silence.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
DEPLOY = ROOT / "deploy"


def _read(path: str) -> str:
    return (DEPLOY / path).read_text(encoding="utf-8")


def _services(compose: str) -> set[str]:
    return set(re.findall(r"^  ([a-z0-9-]+):", compose.split("\nservices:\n")[1].split("\nnetworks:\n")[0], re.M))


@pytest.mark.oracle("property")
def test_every_container_that_runs_with_the_stack_sends_its_log():
    """A service added to compose.yaml and forgotten here would keep its log on the host alone. lexicon-init
    runs on demand and prints to the person who started it."""
    option = _read("compose.logs.yaml")
    stack = _services(_read("compose.yaml").split("\nvolumes:\n")[0])
    assert _services(option) - {"log-relay"} == stack - {"lexicon-init"}
    assert set(re.findall(r"^  ([a-z0-9-]+):\n    logging: \*relayed$", option, re.M)) == stack - {"lexicon-init"}


@pytest.mark.oracle("property")
def test_the_stack_does_not_wait_for_the_other_machine():
    """Docker's driver blocks a container's start unless it is asynchronous; the buffer is on disk and bounded."""
    assert 'fluentd-async: "true"' in _read("compose.logs.yaml")
    relay = _read("logs/relay.yaml")
    assert "type: disk" in relay and "when_full: drop_newest" in relay


@pytest.mark.oracle("standard")
def test_each_side_shows_a_certificate_and_checks_the_other():
    """ASVS 12.3.3, 12.3.4: TLS between the two, each trusting the CA of logs/pki.sh only. Vector ignores a tls
    block without ``enabled``, and then trusts the system's authorities."""
    for side in ("logs/relay.yaml", "logs/receiver.yaml"):
        tls = _read(side).split("    tls:\n")[1]
        for setting in (
            "enabled: true",
            "ca_file: /pki/ca.crt",
            "crt_file: ",
            "key_file: ",
            "verify_certificate: true",
        ):
            assert re.search(rf"^      {re.escape(setting)}", tls, re.M), (side, setting)
    assert "verify_hostname: true" in _read("logs/relay.yaml")
    assert "https://log-receiver:6000" in _read("logs/relay.yaml")
    assert "DNS:log-receiver" in _read("logs/pki.sh")


@pytest.mark.oracle("property")
def test_only_this_host_can_hand_a_line_to_the_relay():
    assert re.findall(r"ports: (\[.*?\])", _read("compose.logs.yaml")) == ['["127.0.0.1:24224:24224"]']


@pytest.mark.oracle("property")
def test_both_sides_run_the_vector_the_weekly_scan_reads():
    """One release, by digest, in three places: bumping one alone would run what is not scanned."""
    files = [_read("compose.logs.yaml"), _read("logs/receiver.compose.yaml")]
    files.append((ROOT / ".github" / "workflows" / "scanner.yml").read_text(encoding="utf-8"))
    found = [re.findall(r"timberio/vector:\S+@sha256:[0-9a-f]{64}", text) for text in files]
    assert found[0] and found == [found[0]] * 3
    for compose in files[:2]:
        assert "cap_drop: [ALL]" in compose and "read_only: true" in compose and "no-new-privileges" in compose
        assert 'user: "65532:65532"' in compose
