"""The passkey sign-in run of CI (scripts/signed_in.py, .github/workflows/signed-in.yml): its rules and its wiring.

The run itself needs Docker and a browser. OWASP ASVS 5.0.0 3.3.1 to 3.3.4 (cookies), 8.2.1 (who may read).
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import signed_in  # noqa: E402

GOOD = {"name": "__Host-xerscope", "secure": True, "httpOnly": True, "sameSite": "Lax", "path": "/"}


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("changed", "faults"),
    [
        ({}, set()),
        ({"secure": False}, {"secure"}),  # 3.3.1
        ({"sameSite": "None"}, {"same_site"}),  # 3.3.2
        ({"name": "session"}, {"host"}),  # 3.3.3
        ({"path": "/app"}, {"host"}),
        ({"httpOnly": False}, {"http_only"}),  # 3.3.4
        ({"name": "_streamlit_xsrf", "httpOnly": False}, set()),
        ({"name": "_streamlit_xsrf", "httpOnly": False, "secure": False}, {"secure"}),
        ({"name": "locale", "httpOnly": False, "secure": False, "sameSite": "None"}, {"same_site"}),
    ],
)
def test_the_cookie_rule(changed, faults):
    assert signed_in.cookie_faults(GOOD | changed) == faults


@pytest.mark.oracle("property")
def test_each_cookie_set_apart_is_in_the_record_with_its_reason():
    (row,) = [line for line in _read("docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md").splitlines()
              if line.startswith("| 3.3.1 to 3.3.4 |")]  # fmt: skip
    assert all(f"`{name}`" in row for name in signed_in.COOKIES_APART)


@pytest.mark.oracle("property")
def test_the_run_is_a_workflow_of_its_own_that_gates_no_publish():
    workflow = _read(".github/workflows/signed-in.yml")
    on = workflow[workflow.index("\non:") : workflow.index("\nconcurrency:")]
    assert re.findall(r"^  (\w+):", on, re.M) == ["pull_request", "workflow_dispatch", "schedule"]
    assert '"deploy/**"' in on and '"src/xerscope/app/**"' in on and '"Dockerfile"' in on
    assert not re.search(r"signed[-_]in|playwright", _read(".github/workflows/tests.yml"))
    # the edge from the first `up`: Caddy shares the namespace of the node it starts with
    assert "      COMPOSE_FILE: compose.yaml:ci/compose.edge.yaml\n" in workflow
    order = ["docker build", "pki.sh 65532", "docker compose up -d --wait", "scripts/signed_in.py --client-secret"]
    assert [workflow.index(step) for step in order] == sorted(workflow.index(step) for step in order)


@pytest.mark.oracle("property")
def test_the_edge_replaces_tailscale_and_the_certificate_authority_and_nothing_else():
    """What the run proves is the stack of deploy/compose.yaml: an override of another service would hide a fault.
    Each Caddy is told the test authority's address and the root of its API, nothing more: its Caddyfile, user,
    folders and limits are the host's."""
    override = _read("deploy/ci/compose.edge.yaml")
    services = override[override.index("\nservices:") :]
    assert re.findall(r"^  ([\w-]+):$", services, re.M) == [
        "tailscale",
        "tailscale-auth",
        "caddy",
        "caddy-auth",
        "pebble",
    ]
    for name in ("caddy", "caddy-auth"):
        block = re.search(rf"^  {name}:\n((?:    .*\n)+)", services, re.M).group(1)
        assert [line.strip() for line in block.splitlines()] == [
            "environment: *acme",
            "volumes:",
            "- ./ci/pebble.minica.pem:/ci/pebble.minica.pem:ro",
        ], name
    ports = re.findall(r'"([\d.]+):\d+:\d+"', override)
    assert ports == ["127.0.0.1"] * 3  # reachable from the runner only
