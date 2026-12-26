"""deploy/ on two machines (ADR-0048): the relay holds nothing to steal, the services open three ports to it alone."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
SERVICES_ADDRESS, RELAY_ADDRESS = "192.0.2.20", "198.51.100.10"  # RFC 5737
SETTINGS = {
    "XERSCOPE_PATH": "prefix",
    "XERSCOPE_AUTH_PATH": "entry",
    "XERSCOPE_HOST": "app.example.ts.net",
    "XERSCOPE_AUTH_HOST": "auth.example.ts.net",
    "XERSCOPE_OIDC_CLIENT_ID": "client",
    "XERSCOPE_SERVICES_ADDRESS": SERVICES_ADDRESS,
    "XERSCOPE_RELAY_ADDRESS": RELAY_ADDRESS,
}
ONE, RELAY, PROTECTED = "compose.yaml", "compose.relay.yaml", "compose.services.yaml"
# all the relay mounts: Caddy's rules and certificates, the public half of the internal CA, tailscaled's own files
RELAY_MOUNTS = {"Caddyfile", "Caddyfile.auth", "pki/ca.crt", "caddy-data/app", "caddy-data/auth"} | {
    "tailscale-serve.json",
    "tailscale-state",
    "tailscale-auth-state",
}
# what a service of the two files may say otherwise than compose.yaml's
OTHERWISE = {"networks", "extra_hosts", "depends_on", "ports", "dns", "environment", "command"}

pytestmark = [
    pytest.mark.skipif(sys.platform != "linux" or shutil.which("docker") is None, reason="needs docker compose"),
    pytest.mark.oracle("property"),
]


def _config(name: str, without: str = "") -> subprocess.CompletedProcess:
    """Ask Compose for what it makes of a file of deploy/, one setting left out."""
    settings = {key: value for key, value in SETTINGS.items() if key != without}
    command = ["docker", "compose", "-f", name, "--env-file", os.devnull, "--profile", "lexicon", "config"]
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("XERSCOPE_", "COMPOSE_"))}
    return subprocess.run(
        [*command, "--format", "json"],
        cwd=DEPLOY,
        env=environment | settings,
        capture_output=True,
        text=True,
        check=False,
    )


def _stack(name: str) -> dict:
    answer = _config(name)
    assert answer.returncode == 0, answer.stderr
    return json.loads(answer.stdout)


def _dialled_by(caddyfile: str) -> set[tuple[str, str]]:
    """(name, port) of every service a Caddyfile asks."""
    rules = re.sub(r"(?m)(^|\s)#.*$", "", (DEPLOY / caddyfile).read_text(encoding="utf-8"))
    return set(re.findall(r"(?:reverse_proxy|forward_auth)\s+(?:@\w+\s+)?https://([\w-]+):(\d+)", rules))


def test_every_service_runs_on_exactly_one_machine():
    """A service added to compose.yaml and to neither file would run nowhere without a word."""
    relay, protected = set(_stack(RELAY)["services"]), set(_stack(PROTECTED)["services"])
    assert not relay & protected
    assert relay | protected == set(_stack(ONE)["services"])


@pytest.mark.parametrize("name", [RELAY, PROTECTED])
def test_a_service_is_the_one_of_the_single_machine_but_for_its_connections(name):
    """Read-only root, no capability, memory caps, users, images: none is lost on the way."""
    alone = _stack(ONE)["services"]
    for service, settings in _stack(name)["services"].items():
        differing = {key for key in alone[service].keys() | settings if alone[service].get(key) != settings.get(key)}
        assert differing <= OTHERWISE, service
        if name == PROTECTED:  # the app and Pocket ID on no common network (ADR-0031), the store alone on its own
            assert set(settings.get("networks") or {}) == set(alone[service].get("networks") or {}), service


def test_the_relay_holds_no_secret_reader_export_or_key_of_the_services():
    stack = _stack(RELAY)
    assert "secrets" not in stack
    for name, service in stack["services"].items():
        assert "secrets" not in service and "ports" not in service, name
        mounts = {mount["source"].removeprefix(f"{DEPLOY.as_posix()}/") for mount in service.get("volumes", [])}
        assert mounts <= RELAY_MOUNTS, name


def test_the_three_ports_are_the_ones_the_relay_dials_and_no_other():
    protected, relay = _stack(PROTECTED)["services"], _stack(RELAY)["services"]
    published = {
        (service, port["host_ip"], port["published"], str(port["target"]))
        for service, settings in protected.items()
        for port in settings.get("ports", [])
    }
    assert published == {
        ("xerscope", SERVICES_ADDRESS, "8501", "8501"),
        ("oauth2-proxy", SERVICES_ADDRESS, "4443", "4443"),
        ("pocket-id", SERVICES_ADDRESS, "1411", "1411"),
    }
    dialled = {"tailscale": _dialled_by("Caddyfile"), "tailscale-auth": _dialled_by("Caddyfile.auth")}
    assert {port for _, port in dialled["tailscale"] | dialled["tailscale-auth"]} == {port for *_, port in published}
    for node, upstreams in dialled.items():  # Caddy reads its node's file of names
        assert set(relay[node]["extra_hosts"]) == {f"{name}={SERVICES_ADDRESS}" for name, _ in upstreams}, node


def test_the_services_believe_the_relay_alone_about_a_visitor():
    services = _stack(PROTECTED)["services"]
    believed = [flag for flag in services["oauth2-proxy"]["command"] if flag.startswith("--trusted-proxy-ip")]
    assert believed == [f"--trusted-proxy-ip={RELAY_ADDRESS}/32"]
    assert services["pocket-id"]["environment"]["TRUST_PROXY"] == f"{RELAY_ADDRESS}/32"


def test_no_service_has_a_way_out():
    """A network that publishes a port has a gateway: without address translation nothing outside answers what a
    container sends, and no name is passed on to the machine's DNS. The signed-in workflow asks the same of a running
    stack (deploy/ci/no_way_out.sh)."""
    stack = _stack(PROTECTED)
    reachable = {name for name, network in stack["networks"].items() if not network.get("internal")}
    assert reachable == {"internal", "identity"}
    for name in reachable:
        options = stack["networks"][name].get("driver_opts", {})
        assert options.get("com.docker.network.bridge.enable_ip_masquerade") == "false", name
    for name, service in stack["services"].items():
        if reachable & set(service.get("networks") or {}):
            assert service["dns"] == ["127.0.0.1"], name
    workflow = (DEPLOY.parent / ".github" / "workflows" / "signed-in.yml").read_text(encoding="utf-8")
    assert re.search(r"^\s+sh ci/no_way_out\.sh ", workflow, re.M)


@pytest.mark.parametrize(
    ("name", "left_out"),
    [
        (RELAY, "XERSCOPE_SERVICES_ADDRESS"),
        (PROTECTED, "XERSCOPE_SERVICES_ADDRESS"),
        (PROTECTED, "XERSCOPE_RELAY_ADDRESS"),
    ],
)
def test_a_missing_address_stops_the_start(name, left_out):
    """Without the first, Docker would publish on every address; without the second, no visitor would be known."""
    answer = _config(name, without=left_out)
    assert answer.returncode != 0 and left_out in answer.stderr


def test_one_machine_stays_the_default():
    """compose.yaml alone publishes nothing, keeps its networks closed and believes its own Caddy."""
    alone = json.loads(_config(ONE, without="XERSCOPE_RELAY_ADDRESS").stdout)
    assert "--trusted-proxy-ip=172.30.31.10/32" in alone["services"]["oauth2-proxy"]["command"]
    assert not any("ports" in service for service in alone["services"].values())
    assert {name for name, network in alone["networks"].items() if not network.get("internal")} == {"egress"}
    assert "# COMPOSE_FILE=" in (DEPLOY / ".env.example").read_text(encoding="utf-8")
