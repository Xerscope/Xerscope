"""Copy Pocket ID's public keys to the file the app checks ID tokens with (app/access/id_token.py, ADR-0031).

The app has no route to Pocket ID, by design, and nothing in the xerscope package opens a connection. The
issuer-keys service of compose.yaml has that route, and no other: it runs this file, on its own, at each start of
the stack, writes the keys in a volume the app mounts read-only, and stops.

    python issuer_keys.py https://idp:1411/.well-known/jwks.json --ca /pki/ca.crt --out /issuer/jwks.json

The answer comes over TLS from the internal CA only. A file already there stays when Pocket ID does not answer.
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

MAX_BYTES = 64 * 1024  # two or three keys make 2 kB
TRIES, PAUSE_SECONDS = 30, 2.0  # Pocket ID starts beside this service: a minute is ten times what it takes
PUBLIC_FIELDS = ("kty", "kid", "use", "alg", "n", "e")


def public_keys(answer: bytes) -> str:
    """Return the RSA keys of a JSON Web Key Set as the text to keep: their public fields and nothing else."""
    keys = [_public_half(key) for key in json.loads(answer)["keys"] if key.get("kty") == "RSA"]
    if not keys:
        raise ValueError("the issuer lists no RSA key")
    return json.dumps({"keys": keys}, indent=2) + "\n"


def _public_half(key: dict) -> dict:
    return {name: key[name] for name in PUBLIC_FIELDS if name in key}


def fetch(url: str, ca: Path) -> bytes:
    """Return the issuer's answer, over TLS 1.3 from a server the CA signed."""
    if not url.startswith("https://"):
        raise ValueError("the keys are read over https only")
    context = ssl.create_default_context(cafile=str(ca))
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    with urllib.request.urlopen(url, timeout=5, context=context) as answer:  # nosec B310: https, checked above
        return answer.read(MAX_BYTES + 1)[:MAX_BYTES]


def write(text: str, out: Path) -> None:
    """Replace the file in one step, readable by the app's account: a page never reads half of it."""
    handle, name = tempfile.mkstemp(dir=out.parent, prefix=".jwks-")
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(text)
    Path(name).chmod(0o644)  # public keys
    Path(name).replace(out)


def copy(url: str, ca: Path, out: Path) -> str | None:
    """Copy the keys once; return None when it is done, else why not."""
    try:
        write(public_keys(fetch(url, ca)), out)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return f"{type(error).__name__}: {error}"
    return None


def main() -> int:
    """Copy the keys, waiting for Pocket ID to start; return 1 when it never answered."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("url")
    parser.add_argument("--ca", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for attempt in range(1, TRIES + 1):
        fault = copy(args.url, args.ca, args.out)
        if fault is None:
            print(f"issuer keys written to {args.out}")
            return 0
        print(f"issuer keys not written, try {attempt} of {TRIES}: {fault}", file=sys.stderr)
        time.sleep(PAUSE_SECONDS)
    return 1


if __name__ == "__main__":
    sys.exit(main())
