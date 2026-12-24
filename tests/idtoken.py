"""ID tokens as Pocket ID signs them, for the sign-in tests: RS256 written out from RFC 8017, two synthetic keys.

The signature does not come from the library the app verifies with: RSASSA-PKCS1-v1_5 with SHA-256 is the
SHA-256 of the text, behind the fixed DigestInfo prefix, padded to the key's size, raised to the private
exponent (RFC 8017 §8.2.1 and §9.2). The keys are made for each run and sign nothing else.
"""

import base64
import functools
import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://auth.example.test"
CLIENT = "xerscope-client"
KEY_ID = "issuer-key"
SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")  # RFC 8017 §9.2, note 1


@functools.cache
def key(name: str) -> tuple[int, int, int]:
    """Return the modulus, the public and the private exponent of the RSA key of that name."""
    made = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_numbers()
    return made.public_numbers.n, made.public_numbers.e, made.d


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def b64_int(number: int) -> str:
    return b64(number.to_bytes((number.bit_length() + 7) // 8, "big"))


def jwk(name: str, key_id: str = KEY_ID) -> dict:
    """Return the public half of a key as Pocket ID lists it."""
    n, e, _ = key(name)
    return {"alg": "RS256", "e": b64_int(e), "kid": key_id, "kty": "RSA", "n": b64_int(n), "use": "sig"}


def write_keys(path: Path) -> Path:
    """Write the issuer's key set, as the issuer-keys service does."""
    path.write_text(json.dumps({"keys": [jwk("issuer")]}), encoding="utf-8")
    return path


def claims(issued_at: int, **changes) -> dict:
    """Return the claims of a passkey sign-in; a change to None leaves the claim out."""
    made = {
        "iss": ISSUER,
        "aud": [CLIENT],
        "sub": "7f3c1a52-0000-4000-8000-000000000001",
        "email": "ann@example.com",
        "type": "id-token",
        "iat": issued_at,
        "exp": issued_at + 3600,
        "rat": issued_at - 25,
        "auth_time": issued_at - 20,
        "amr": ["phr"],
    }
    return {name: value for name, value in (made | changes).items() if value is not None}


def unsigned(content: dict, header: dict | None = None) -> str:
    """Return the text a signature covers: the header and the claims."""
    head = {"alg": "RS256", "typ": "JWT", "kid": KEY_ID} | (header or {})
    return ".".join(b64(json.dumps(part).encode()) for part in (head, content))


def bearer(content: dict, header: dict | None = None, signer: str = "issuer") -> str:
    """Return the ``Authorization`` value of a token signed by the key named ``signer``."""
    text = unsigned(content, header)
    n, _, d = key(signer)
    digest = SHA256_DIGEST_INFO + hashlib.sha256(text.encode()).digest()
    size = (n.bit_length() + 7) // 8
    padded = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    signature = pow(int.from_bytes(padded, "big"), d, n).to_bytes(size, "big")
    return f"Bearer {text}.{b64(signature)}"
