"""docs/security.md states the numbers in force, each read in the file that sets it (OWASP ASVS 5.0.0 V2, V11, V15)."""

import re
from pathlib import Path

import pytest

from xerscope.analysis.quality.standards import MAX_CHECKS, MAX_LONG_TEXT, MAX_SHORT_TEXT
from xerscope.config import DEFAULT_SETTINGS

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _row(first_cell: str) -> str:
    (row,) = [line for line in _read("docs/security.md").splitlines() if line.startswith(f"| {first_cell} |")]
    return row


@pytest.mark.oracle("property")
def test_the_limits_are_the_ones_in_force():
    caddy, compose = _read("deploy/Caddyfile"), _read("deploy/compose.yaml")
    requests, uploads = re.findall(r"events (\d+)", caddy)
    windows = re.findall(r"window (\w+)", caddy)
    assert windows == ["1m", "10m"] and f"{requests} a minute" in _row("Requests per visitor")
    assert re.findall(r"events (\d+)", _read("deploy/Caddyfile.auth")) == [requests]
    assert f"{uploads} in 10 minutes" in _row("Uploads per visitor")
    size = re.search(r'STREAMLIT_SERVER_MAX_UPLOAD_SIZE: "(\d+)"', compose).group(1)
    assert f"| {size} MB |" in _row("An upload")
    standard = _row("A standard")
    assert all(f"{value} " in standard for value in (MAX_CHECKS, MAX_SHORT_TEXT, MAX_LONG_TEXT))
    session = _row("A session")
    assert f"{DEFAULT_SETTINGS.sign_in_max_hours:g} hours" in session
    assert f"{DEFAULT_SETTINGS.sign_in_idle_minutes:g} minutes" in session
    assert "XERSCOPE_MEM_LIMIT:-2g" in compose and "2 GB" in _row("Memory of the app")


@pytest.mark.oracle("property")
def test_every_secret_of_the_stack_is_in_the_key_table():
    """A secret added to the stack needs its row: what it protects, when it is renewed, what a leak asks for."""
    compose, page = _read("deploy/compose.yaml"), _read("docs/security.md")
    files = set(re.findall(r"file: \./(secrets/\w+)", compose))
    assert files and all(f"| `{name}` |" in page for name in files)
    days = re.search(r"^days=(\d+)", _read("deploy/pki.sh"), re.M).group(1)
    assert f"{days} days" in _row("`pki/*.key`")
    assert "prime256v1" in _read("deploy/pki.sh") and "P-256" in _row("`pki/*.key`")


@pytest.mark.oracle("standard")
def test_the_documents_say_where_the_visitor_tls_ends():
    """ASVS 12.3.4: every TLS client inside the stack trusts the internal CA only. The browser's TLS ends in
    Caddy (ADR-0046), so tailscaled is no TLS client of the stack and holds no key of the public names."""
    assert "HTTPS" not in _read("deploy/tailscale-serve.json")
    (row,) = [line for line in _read("docs/security.md").splitlines() if line.startswith("| The browser |")]
    assert "| Caddy" in row and "tailscaled" in row
    assert "public roots" not in _read("docs/security.md") + _read("docs/deploy.md") + _read("deploy/compose.yaml")
    assert "| The certificate key of each public name (`caddy-data/`" in _read("docs/security.md")


@pytest.mark.oracle("standard")
def test_a_leaked_acme_account_is_deactivated_before_its_key_is_deleted():
    """RFC 8555 §7.3.6: the request that deactivates an account is signed with that account's key."""
    row = _row("The ACME account key (in the same folders)")
    assert row.index("deactivate the account") < row.index("delete `caddy-data/<node>/caddy/acme`")
