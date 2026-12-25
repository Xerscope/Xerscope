"""What our build of Pocket ID refuses, asked of the server itself, past caddy-auth (deploy/pocket-id/Dockerfile).

On a new Pocket ID (no account yet) it makes the first administrator, whose session needs no passkey before one
is added, and a confidential client with PKCE unchecked, so that only the server's own setting can refuse. Then:

- an authorization request with PKCE S256 yields a code, and the code a refresh token;
- the same request with ``code_challenge_method=plain``, without a method, or without a challenge is refused;
- the refresh token is refused (OWASP ASVS 5.0.0 10.4.6 and 10.4.8).

Pocket ID tells an authorization error to the client's callback, after the reader has signed in and consented.

The CI job ``deploy`` (.github/workflows/tests.yml) runs it on the runner, in Pocket ID's network namespace:

    sudo nsenter --target <pid> --net python3 scripts/idp_refusals.py --ca deploy/pki/ca.crt

Exit status 0 when every check holds, 1 otherwise; each check prints one line.
"""

import argparse
import base64
import contextlib
import hashlib
import http.client
import json
import secrets
import socket
import ssl
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit

CLIENT, CALLBACK = "ci-refusals", "https://client.example/callback"
SERVER_NAME = "idp"  # of Pocket ID's certificate (deploy/pki.sh)


class PocketID:
    """Pocket ID over TLS, with the cookies it has set, as one browser would."""

    def __init__(self, address: tuple[str, int], ca: str) -> None:
        self.address = address
        self.ca = ca
        self.cookies: dict[str, str] = {}

    def ask(self, method: str, path: str, body: str = "", headers: dict[str, str] | None = None):
        """Return the status, the headers and the body of one answer; redirects are not followed."""
        context = ssl.create_default_context(cafile=self.ca)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        connection = http.client.HTTPSConnection(SERVER_NAME, context=context)
        plain = socket.create_connection(self.address, timeout=20)
        connection.sock = context.wrap_socket(plain, server_hostname=SERVER_NAME)
        cookie = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        connection.request(method, path, body or None, {"Cookie": cookie} | (headers or {}))
        answer = connection.getresponse()
        for line in answer.headers.get_all("Set-Cookie") or []:
            name, value = line.split(";", 1)[0].split("=", 1)
            self.cookies[name] = value
        text = answer.read().decode()
        connection.close()
        return answer.status, answer.headers, text

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        """Call Pocket ID's JSON API; raise on any refusal."""
        sent = json.dumps(body) if body is not None else ""
        status, _, text = self.ask(method, path, sent, {"Content-Type": "application/json"})
        if status >= 300:
            raise RuntimeError(f"{method} {path}: {status} {text[:300]}")
        return json.loads(text or "{}")


def wait_until_up(server: PocketID) -> None:
    for _ in range(60):
        with contextlib.suppress(OSError):  # not listening yet
            if server.ask("GET", "/.well-known/openid-configuration")[0] == 200:
                return
        time.sleep(1)
    raise RuntimeError("Pocket ID does not answer")


def make_admin_and_client(server: PocketID) -> str:
    """Make the first account and the client; return the client's secret."""
    account = {"username": "ci-admin", "firstName": "Ci", "lastName": "Admin", "email": "ci-admin@example.com"}
    server.call("POST", "/api/signup/setup", account)
    client = {"id": CLIENT, "name": CLIENT, "callbackURLs": [CALLBACK], "pkceEnabled": False}
    server.call("POST", "/api/oidc/clients", client)
    secret = secrets.token_hex(24)
    server.call("POST", f"/api/oidc/clients/{CLIENT}/secrets", {"secret": secret})
    return secret


def authorize(server: PocketID, challenge: dict[str, str]) -> dict[str, str]:
    """Ask for a code, sign in and consent as asked; return what reaches the client's callback."""
    query = {"response_type": "code", "client_id": CLIENT, "redirect_uri": CALLBACK, "scope": "openid email"}
    path = "/authorize?" + urlencode(query | {"state": secrets.token_hex(16)} | challenge)
    for _ in range(3):
        status, headers, text = server.ask("GET", path)
        target = urlsplit(headers.get("Location", ""))
        if target.path == "/interaction":
            path = consent(server, parse_qs(target.query)["interaction"][0])
        elif headers.get("Location", "").startswith(CALLBACK):
            return {name: values[0] for name, values in parse_qs(target.query).items()}
        else:
            raise RuntimeError(f"/authorize: {status} {headers.get('Location')} {text[:300]}")
    raise RuntimeError("/authorize: the interaction does not end")


def consent(server: PocketID, interaction: str) -> str:
    """Complete the steps of an interaction; return the address that resumes the request."""
    step = server.call("GET", f"/api/oidc/interactions/{interaction}")["currentStep"]
    for _ in range(4):
        done = server.call("POST", f"/api/oidc/interactions/{interaction}/complete", {"step": step})
        if done.get("redirectUrl"):
            return done["redirectUrl"]
        step = done["interaction"]["currentStep"]
    raise RuntimeError(f"interaction stuck at {step}")


def token(server: PocketID, secret: str, form: dict[str, str]) -> tuple[int, dict]:
    """Return the token endpoint's answer to the client."""
    basic = base64.b64encode(f"{CLIENT}:{secret}".encode()).decode()
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Basic {basic}"}
    status, _, text = server.ask("POST", "/api/oidc/token", urlencode(form), headers)
    return status, json.loads(text)


def run(server: PocketID, check) -> None:
    wait_until_up(server)
    secret = make_admin_and_client(server)
    verifier = secrets.token_urlsafe(48)
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    accepted = authorize(server, {"code_challenge": digest, "code_challenge_method": "S256"})
    check(f"authorize with S256: {sorted(accepted)}", "code" in accepted)
    for name, challenge in {
        "with plain": {"code_challenge": verifier, "code_challenge_method": "plain"},
        "without a method": {"code_challenge": verifier},
        "without a challenge": {},
    }.items():
        answer = authorize(server, challenge)
        refused = "code" not in answer and answer.get("error") == "invalid_request"
        check(f"authorize {name}: {answer.get('error', 'a code')}", refused)
    form = {"grant_type": "authorization_code", "code": accepted.get("code", ""), "redirect_uri": CALLBACK}
    status, answer = token(server, secret, form | {"code_verifier": verifier})
    check(f"the code and its verifier: {status}, a refresh token with it", status == 200 and "refresh_token" in answer)
    form = {"grant_type": "refresh_token", "refresh_token": answer.get("refresh_token", "")}
    status, answer = token(server, secret, form)
    check(
        f"that refresh token: {status} {answer.get('error')}",
        status == 400 and answer.get("error") == "invalid_request",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--address", default="127.0.0.1:1411", help="host:port Pocket ID listens on")
    parser.add_argument("--ca", required=True, help="the certificate authority of its certificate")
    args = parser.parse_args()
    host, port = args.address.rsplit(":", 1)
    server = PocketID((host, int(port)), args.ca)
    failed = []

    def check(sentence: str, holds: bool) -> None:
        print(f"{'ok   ' if holds else 'FAULT'} {sentence}", flush=True)
        if not holds:
            failed.append(sentence)

    run(server, check)
    print(f"{len(failed)} fault(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
