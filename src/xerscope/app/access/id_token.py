"""The ID token oauth2-proxy hands over with each request: verified here, never trusted (ADR-0031).

Pocket ID signs the token with a key only it holds. The app checks the signature with the public half
(deploy/issuer_keys.py keeps the file up to date), so whoever reaches the app without going through a sign-in cannot
name a reader or a sign-in time (OWASP ASVS 5.0.0 9.1.1). Refused, whatever its other claims say:

- a token without a signature, or signed with anything but RS256 (9.1.2);
- a key the file does not hold: one the token carries or points to is never used (9.1.3);
- a token of another issuer or for another application (9.2.3, 10.5.4: this client is its only audience),
  or that is not an ID token (9.2.2);
- a sign-in during which the passkey was not asked for (6.8.4).

The token's expiry, one hour at Pocket ID, is judged in ``sign_in``: it depends on when the page's connection opened.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import jwt

ALGORITHM = "RS256"  # Pocket ID's default, the only one oauth2-proxy accepts here too
REQUIRED = ["iss", "aud", "sub", "iat", "email", "rat", "auth_time", "exp"]
# A passkey answer is good for 3 minutes at Pocket ID (v2.19.3 webauthn/service.go), so a sign-in that asked for
# one was authenticated at most that long before the authorization request (``rat``). Earlier: an open Pocket ID
# session was used again, without the passkey.
PASSKEY_ANSWER_SECONDS = 3 * 60


class Refused(ValueError):
    """The token does not name a reader; the message says why, for the log, and holds nothing of the token."""


@dataclass(frozen=True)
class Issuer:
    """Whose tokens the app accepts: the public name of Pocket ID, the app's client there, the file of its keys."""

    url: str
    client_id: str
    keys: Path


def issuer_from_environment() -> Issuer:
    """Return the issuer deploy/compose.yaml names; a setting left out refuses every token."""
    return Issuer(
        url=os.environ.get("XERSCOPE_ISSUER", ""),
        client_id=os.environ.get("XERSCOPE_OIDC_CLIENT_ID", ""),
        keys=Path(os.environ.get("XERSCOPE_ISSUER_KEYS", "")),
    )


def verified_claims(authorization: str, issuer: Issuer) -> dict:
    """Return the claims of the ID token in an ``Authorization: Bearer`` value, or raise ``Refused``."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Refused("no ID token")
    if not issuer.url or not issuer.client_id:
        raise Refused("XERSCOPE_ISSUER or XERSCOPE_OIDC_CLIENT_ID is not set")
    try:
        header = jwt.get_unverified_header(token)
        claims = jwt.decode(
            token,
            key=_key_named(header.get("kid"), issuer.keys),
            algorithms=[ALGORITHM],
            audience=issuer.client_id,
            issuer=issuer.url,
            options={
                "require": REQUIRED,
                "enforce_minimum_key_length": True,
                "verify_exp": False,  # sign_in.expiry_refusal compares it with the clock
                "verify_iat": False,  # sign_in.refusal compares it with the clock
            },
        )
    except jwt.PyJWTError as error:
        raise Refused(f"ID token refused ({type(error).__name__})") from None
    _check_audience(claims["aud"], issuer.client_id)
    _check_kind(header, claims)
    _check_passkey_was_asked(claims)
    return claims


def _key_named(key_id: object, path: Path) -> jwt.PyJWK:
    """Return the issuer's key of that name, read again each time: the file changes when Pocket ID's key does."""
    try:
        keys = jwt.PyJWKSet.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, AttributeError, jwt.PyJWTError):
        raise Refused("no usable key of the issuer: see the log of the issuer-keys service") from None
    for key in keys:
        if key.key_id is not None and key.key_id == key_id:
            return key
    raise Refused("signed with a key the issuer's file does not hold")


def _check_audience(audience: object, client_id: str) -> None:
    """Refuse a token that also names another application (OpenID Connect Core 1.0, 3.1.3.7, step 3)."""
    if audience not in (client_id, [client_id]):
        raise Refused("made for another application too")


def _check_kind(header: dict, claims: dict) -> None:
    """Refuse an access token or any other token of the same issuer: Pocket ID writes what each one is."""
    if str(header.get("typ", "JWT")).upper() != "JWT" or claims.get("type") != "id-token":
        raise Refused("not an ID token")


def _check_passkey_was_asked(claims: dict) -> None:
    """Refuse a sign-in Pocket ID gave from a session already open, without asking for the passkey."""
    moments = [claims[name] for name in ("iat", "exp", "rat", "auth_time")]
    if any(isinstance(moment, bool) or not isinstance(moment, int) for moment in moments):
        raise Refused("a time of the ID token is not a whole number")
    if claims["auth_time"] < claims["rat"] - PASSKEY_ANSWER_SECONDS:
        raise Refused("the passkey was not asked for at this sign-in")
