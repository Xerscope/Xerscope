#!/usr/bin/env python3
"""Check once a day, on the app's machine and as root, that the certificates of the stack are well and all ours.

    certificates.py <project folder> <public name> [<public name>...]

It reads certificates, never a key, and writes one line to syslog, which rsyslog carries to the logs machine
(deploy/logs/receive.conf mails on it, ADR-0046):

    ok: ...                nothing to do
    problem: ...           a certificate is missing or close to its end, or Certificate Transparency shows one
                           of a public name whose key we do not hold
    could not look: ...    the question could not be asked or its answer not trusted: never taken for "ok"

Certificate Transparency is asked through Cert Spotter's API (sslmate.com/help/reference/ct_search_api_v1), by
the public key, never by the serial number, which its documentation warns against. Our keys: those of the
certificates in caddy-data/, kept in caddy-data/known-keys (Caddy makes a new key at each renewal). A line added
there by hand accepts a certificate. An account's API key, if any, in caddy-data/certspotter-token.

Python's standard library and openssl only. Exit status 0 when the line says ok, 1 otherwise.
"""

import argparse
import base64
import hashlib
import json
import ssl
import subprocess
import sys
import syslog
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SEARCH = "https://api.certspotter.com/v1/issuances"
PUBLIC_SHARE_LEFT = 4  # a problem under a quarter of the lifetime; Caddy renews at a third (certmagic maintain.go)
INTERNAL_DAYS_LEFT = 30  # pki.sh's certificates are made by hand, once a year
DAY = 86_400
PAGES = 20  # of a name's answer; more is not trusted


@dataclass
class Certificate:
    """A certificate file: its validity, in seconds since 1970, and the SHA-256 of its public key."""

    path: Path
    start: float
    end: float
    key: str


class CouldNotLook(Exception):
    """The question could not be asked, or its answer cannot be trusted."""


def openssl(*arguments: str) -> str:
    """Return what openssl writes."""
    return subprocess.run(["openssl", *arguments], check=True, capture_output=True).stdout.decode()


def read_certificate(path: Path) -> Certificate:
    """Return the dates and the key's hash of the first certificate of a PEM file."""
    text = openssl("x509", "-in", str(path), "-noout", "-startdate", "-enddate", "-pubkey")
    start, end = (ssl.cert_time_to_seconds(line.split("=", 1)[1]) for line in text.splitlines()[:2])
    public_key = base64.b64decode(text.split("-----")[2])
    return Certificate(path, start, end, hashlib.sha256(public_key).hexdigest())


def certificate_of(project: Path, name: str) -> Certificate | None:
    """Return the certificate of a public name in caddy-data/, the latest to end if two authorities gave one."""
    found = [read_certificate(path) for path in project.glob(f"caddy-data/*/caddy/certificates/*/{name}/{name}.crt")]
    return max(found, key=lambda certificate: certificate.end, default=None)


def public_problems(name: str, certificate: Certificate | None, now: float) -> list[str]:
    """Return what is wrong with a public certificate: absent, or under a quarter of its lifetime left."""
    if certificate is None:
        return [f"no certificate for {name} in caddy-data/"]
    if certificate.end - now >= (certificate.end - certificate.start) / PUBLIC_SHARE_LEFT:
        return []
    return [f"the certificate of {name} ends in {(certificate.end - now) / DAY:.1f} days and was not renewed"]


def internal_problems(project: Path, now: float) -> list[str]:
    """Return the certificates of pki.sh that end within 30 days, or their absence."""
    certificates = [read_certificate(path) for path in sorted((project / "pki").glob("*.crt"))]
    if not certificates:
        return ["no certificate in pki/"]
    return [
        f"pki/{certificate.path.name} ends in {(certificate.end - now) / DAY:.1f} days (sh pki.sh)"
        for certificate in certificates
        if certificate.end - now < INTERNAL_DAYS_LEFT * DAY
    ]


def our_keys(project: Path, current: list[Certificate]) -> set[str]:
    """Return the keys that were ever ours, the current ones written to caddy-data/known-keys first."""
    path = project / "caddy-data" / "known-keys"
    lines = path.read_text(encoding="ascii").splitlines() if path.exists() else []
    known = {line.split()[0] for line in lines if line.strip() and not line.startswith("#")}
    new = sorted({certificate.key for certificate in current} - known)
    if new:
        path.write_text("".join(f"{line}\n" for line in lines + new), encoding="ascii")
    return known | set(new)


def ask(url: str, token: str) -> list:
    """Return one page of an answer; anything but a JSON list, errors and limits included, is not looked at."""
    request = urllib.request.Request(url, headers={"User-Agent": "certificate-check"})
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")  # never to where a redirect leads
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            page = json.loads(answer.read())
    except (OSError, ValueError) as error:  # HTTP errors (429 too), no network, a truncated or other answer
        raise CouldNotLook(f"the search failed: {error}") from error
    if not isinstance(page, list):
        raise CouldNotLook("the search answered something else than a list")
    return page


def issuances(name: str, search: str, token: str) -> list[tuple[str, str]]:
    """Return (key, end) of every unexpired certificate logged for ``name``, wildcards included, page by page."""
    found, after = [], ""
    for _ in range(PAGES):
        query = {"domain": name, "match_wildcards": "true", "after": after}
        page = ask(f"{search}?{urllib.parse.urlencode(query)}", token)
        if not page:
            return found
        try:
            found += [(str(item["pubkey_sha256"]).lower(), str(item["not_after"])) for item in page]
            after = str(page[-1]["id"])
        except (KeyError, TypeError) as error:
            raise CouldNotLook(f"the search's answer lacks {error}") from error
    raise CouldNotLook(f"more than {PAGES} pages for {name}")


def unknown_certificates(name: str, ours: Certificate | None, known: set[str], search: str, token: str) -> list[str]:
    """Return the logged certificates of ``name`` whose key we never held; an answer without ours is not trusted."""
    found = issuances(name, search, token)
    unknown = [
        f"a certificate for {name} with a key we do not hold, {key}, valid until {end}"
        for key, end in dict.fromkeys(found)
        if key not in known
    ]
    if ours and not unknown and ours.key not in {key for key, _ in found}:
        raise CouldNotLook(f"the answer for {name} does not show our own certificate")
    return unknown


def look(project: Path, names: list[str], search: str, now: float) -> str:
    """Return the line to log: every name is looked at, one that cannot be does not hide what another shows."""
    current = {name: certificate_of(project, name) for name in names}
    problems = internal_problems(project, now)
    for name in names:
        problems += public_problems(name, current[name], now)
    held = [certificate for certificate in current.values() if certificate]
    known = our_keys(project, held)
    token_file = project / "caddy-data" / "certspotter-token"
    token = token_file.read_text(encoding="ascii").strip() if token_file.exists() else ""
    failures = []
    for name, certificate in current.items():
        try:
            problems += unknown_certificates(name, certificate, known, search, token)
        except CouldNotLook as error:
            failures.append(str(error))
    if problems:
        return "problem: " + "; ".join(problems + [f"could not look: {failure}" for failure in failures])
    if failures:
        return "could not look: " + "; ".join(failures)
    until = ", ".join(f"{name} {(current[name].end - now) / DAY:.0f} days" for name in names)
    return f"ok: {until}; no unknown certificate"


def main(arguments: list[str] | None = None) -> int:
    """Log and print one line; return 0 when it says ok."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("project", type=Path, help="the folder of compose.yaml, with caddy-data/ and pki/")
    parser.add_argument("names", nargs="+", help="the public names: XERSCOPE_HOST and XERSCOPE_AUTH_HOST of .env")
    parser.add_argument("--search", default=SEARCH, help="the search's address (the tests')")
    args = parser.parse_args(arguments)
    try:
        line = look(args.project, args.names, args.search, time.time())
    except Exception as error:  # whatever went wrong, the logs machine hears it: silence would pass for health
        line = f"could not look: {type(error).__name__}: {error}"
    line = " ".join(line.split())[:4000]  # one line, whatever a file name or an answer holds
    syslog.openlog("xerscope-certificates", facility=syslog.LOG_DAEMON)
    syslog.syslog(syslog.LOG_WARNING if not line.startswith("ok:") else syslog.LOG_INFO, line)
    print(line)
    return 0 if line.startswith("ok:") else 1


if __name__ == "__main__":
    sys.exit(main())
