"""The ID token of the remote stack is verified in the app, and its keys are copied safely (ADR-0031).

What must be refused comes from the text of OWASP ASVS 5.0.0 (9.1.1 signature, 9.1.2 algorithms, 9.1.3 keys,
9.2.2 kind of token, 9.2.3 audience, 6.8.4 how the reader was authenticated) and RFC 7515 to 7519. Every forged
token keeps the other claims right, so only the forged part can refuse it.
"""

import hashlib
import hmac
import importlib.util
import json
import re
import stat
import sys
from pathlib import Path

import idtoken
import pytest

from xerscope.app.access import id_token, sign_in

DEPLOY = Path(__file__).parents[1] / "deploy"
NOW = 1_800_000_000
MINUTE = 60


@pytest.fixture
def issuer(tmp_path) -> id_token.Issuer:
    return id_token.Issuer(idtoken.ISSUER, idtoken.CLIENT, idtoken.write_keys(tmp_path / "jwks.json"))


def _hs256(secret: bytes) -> str:
    text = idtoken.unsigned(idtoken.claims(NOW), {"alg": "HS256"})
    return f"Bearer {text}.{idtoken.b64(hmac.new(secret, text.encode(), hashlib.sha256).digest())}"


def _with_payload_changed() -> str:
    head, _, signature = idtoken.bearer(idtoken.claims(NOW)).split(".")
    other = idtoken.unsigned(idtoken.claims(NOW, email="bob@example.com")).split(".")[1]
    return f"{head}.{other}.{signature}"


def _public_pem() -> bytes:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    n, e, _ = idtoken.key("issuer")
    form = serialization.PublicFormat.SubjectPublicKeyInfo
    return rsa.RSAPublicNumbers(e, n).public_key().public_bytes(serialization.Encoding.PEM, form)


STRANGER = {"kid": "stranger"}
FORGED = {
    "alg none, no signature": lambda: f"Bearer {idtoken.unsigned(idtoken.claims(NOW), {'alg': 'none'})}.",
    "HS256 with a secret of the forger": lambda: _hs256(b"guessed" * 8),
    "HS256 keyed with the issuer's public key": lambda: _hs256(_public_pem()),
    "another key under the issuer's name": lambda: idtoken.bearer(idtoken.claims(NOW), signer="stranger"),
    "a key the file does not hold": lambda: idtoken.bearer(idtoken.claims(NOW), STRANGER, "stranger"),
    "no key named": lambda: idtoken.bearer(idtoken.claims(NOW), {"kid": None}),
    "the key carried in the token": lambda: idtoken.bearer(
        idtoken.claims(NOW), STRANGER | {"jwk": idtoken.jwk("stranger", "stranger")}, "stranger"
    ),
    "the key at an address in the token": lambda: idtoken.bearer(
        idtoken.claims(NOW), STRANGER | {"jku": "https://stranger.example/jwks.json"}, "stranger"
    ),
    "the issuer's signature on other claims": _with_payload_changed,
}


@pytest.mark.oracle("standard")
def test_a_token_the_issuer_signed_names_the_reader(issuer):
    """RFC 8017's signature, written out in tests/idtoken.py, is the one the app accepts."""
    claims = id_token.verified_claims(idtoken.bearer(idtoken.claims(NOW)), issuer)
    assert (claims["email"], claims["iat"]) == ("ann@example.com", NOW)
    lower = idtoken.bearer(idtoken.claims(NOW)).replace("Bearer", "bearer")  # RFC 9110 §11.1
    assert id_token.verified_claims(lower, issuer) == claims


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("case", FORGED)
def test_a_token_the_issuer_did_not_sign_is_refused(issuer, case):
    with pytest.raises(id_token.Refused):
        id_token.verified_claims(FORGED[case](), issuer)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("case", "changes", "header"),
    [
        ("for another application", {"aud": ["another-client"]}, {}),
        ("no audience", {"aud": None}, {}),
        # OpenID Connect Core 1.0, 3.1.3.7 step 3, and ASVS 5.0.0 10.5.4: no audience but this client
        ("also for another application", {"aud": [idtoken.CLIENT, "another-client"]}, {}),
        ("of another issuer", {"iss": "https://elsewhere.example"}, {}),
        ("an access token", {"type": "access-token"}, {}),
        ("no kind", {"type": None}, {}),
        ("an RFC 9068 access token", {}, {"typ": "at+jwt"}),
        ("no email", {"email": None}, {}),
        ("no sign-in time", {"iat": None}, {}),
        ("a sign-in time that is a text", {"iat": str(NOW)}, {}),
        ("a sign-in time that is true", {"iat": True}, {}),
        ("no expiry", {"exp": None}, {}),
        ("an expiry that is a text", {"exp": str(NOW + 3600)}, {}),
        ("no time of the passkey", {"auth_time": None}, {}),
        ("no time of the request", {"rat": None}, {}),
        # a passkey answer lives 3 minutes at Pocket ID, and it is used after the request came in
        ("passkey 3 min 1 s before the request", {"rat": NOW, "auth_time": NOW - 3 * MINUTE - 1}, {}),
    ],
)
def test_a_signed_token_that_is_not_this_sign_in_is_refused(issuer, case, changes, header):
    with pytest.raises(id_token.Refused):
        id_token.verified_claims(idtoken.bearer(idtoken.claims(NOW, **changes), header), issuer)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    "changes",
    [
        {"rat": NOW, "auth_time": NOW - 3 * MINUTE},  # the limit itself
        {"rat": NOW - 50 * MINUTE, "auth_time": NOW - 49 * MINUTE},  # the consent page left open
        {"amr": ["otp"]},  # enrolled a moment ago with a login code: the passkey was asked all the same
    ],
)
def test_a_real_sign_in_out_of_the_ordinary_is_accepted(issuer, changes):
    assert id_token.verified_claims(idtoken.bearer(idtoken.claims(NOW, **changes)), issuer)["iat"] == NOW


@pytest.mark.oracle("property")
@pytest.mark.parametrize("content", [None, "", "not json", "[]", '{"keys": []}', '{"keys": [{"kty": "RSA"}]}'])
def test_without_a_usable_key_nobody_is_named(issuer, content):
    issuer.keys.unlink()
    if content is not None:
        issuer.keys.write_text(content, encoding="utf-8")
    with pytest.raises(id_token.Refused, match="issuer-keys"):  # the log names the service to look at
        id_token.verified_claims(idtoken.bearer(idtoken.claims(NOW)), issuer)


@pytest.mark.oracle("property")
def test_a_missing_setting_refuses_instead_of_skipping_the_check(issuer):
    signed = idtoken.bearer(idtoken.claims(NOW))
    for url, client in (("", idtoken.CLIENT), (idtoken.ISSUER, "")):
        with pytest.raises(id_token.Refused, match="not set"):
            id_token.verified_claims(signed, id_token.Issuer(url, client, issuer.keys))


@pytest.mark.oracle("standard")
def test_only_the_token_names_the_reader(issuer, monkeypatch, caplog):
    """ASVS 4.1.3, 6.8.2: the unsigned email header no longer counts, and a refusal says why without the token."""
    monkeypatch.setenv("XERSCOPE_ISSUER", issuer.url)
    monkeypatch.setenv("XERSCOPE_OIDC_CLIENT_ID", issuer.client_id)
    monkeypatch.setenv("XERSCOPE_ISSUER_KEYS", str(issuer.keys))
    headers = {
        "X-Auth-Request-Email": "bob@example.com",
        "authorization": idtoken.bearer(idtoken.claims(NOW, email=" Ann@Example.com ")),
        "User-Agent": "Firefox",
        "Sec-Websocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
    }
    sub = "7f3c1a52-0000-4000-8000-000000000001"  # idtoken.claims' reader: the sub names, the email is a label
    expected = sign_in.Reader(sub, NOW, "Firefox", NOW + 60 * MINUTE, "dGhlIHNhbXBsZSBub25jZQ==", "Ann@Example.com")
    assert sign_in.reader_from_headers(headers) == expected
    assert sign_in.reader_from_headers({"X-Auth-Request-Email": "bob@example.com"}) is None
    forged = FORGED["another key under the issuer's name"]()
    with caplog.at_level("WARNING", logger="xerscope.sign_in"):
        assert sign_in.reader_from_headers({"Authorization": forged}) is None
    (message,) = [record.getMessage() for record in caplog.records]
    assert message.startswith("ID token not accepted: ") and "eyJ" not in message


# --- the copy of the keys -------------------------------------------------------------------------

_SPEC = importlib.util.spec_from_file_location("issuer_keys", DEPLOY / "issuer_keys.py")
issuer_keys = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(issuer_keys)


@pytest.mark.oracle("standard")
def test_the_copy_keeps_the_public_fields_of_rsa_keys_only():
    """RFC 7518 §6.3: n and e are public, d and the primes are private. They are not to reach the volume."""
    private = idtoken.jwk("issuer") | {"d": "private", "p": "private"}
    kept = json.loads(issuer_keys.public_keys(json.dumps({"keys": [private, {"kty": "EC", "x": "1"}]}).encode()))
    assert kept == {"keys": [idtoken.jwk("issuer")]}


@pytest.mark.oracle("property")
def test_the_keys_come_over_https_only(tmp_path):
    with pytest.raises(ValueError, match="https"):
        issuer_keys.fetch("http://idp:1411/.well-known/jwks.json", tmp_path / "ca.crt")


@pytest.mark.oracle("property")
def test_the_copy_waits_for_pocket_id_and_keeps_the_old_file_when_it_never_answers(tmp_path, monkeypatch, capsys):
    out, waits = tmp_path / "jwks.json", []
    out.write_text("the last keys", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["issuer_keys", "https://idp", "--ca", "ca.crt", "--out", str(out)])
    monkeypatch.setattr(issuer_keys.time, "sleep", waits.append)
    answers = [ConnectionRefusedError("not yet")] * issuer_keys.TRIES

    def fetch(_url, _ca):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(issuer_keys, "fetch", fetch)
    assert issuer_keys.main() == 1
    assert out.read_text(encoding="utf-8") == "the last keys"
    assert len(waits) == issuer_keys.TRIES and "not yet" in capsys.readouterr().err
    answers += [ConnectionRefusedError("not yet"), json.dumps({"keys": [idtoken.jwk("issuer")]}).encode()]
    assert issuer_keys.main() == 0
    assert json.loads(out.read_text(encoding="utf-8")) == {"keys": [idtoken.jwk("issuer")]}
    assert [path.name for path in tmp_path.iterdir()] == ["jwks.json"]  # no temporary file left
    if sys.platform != "win32":
        assert stat.S_IMODE(out.stat().st_mode) == 0o644


@pytest.mark.oracle("property")
def test_the_app_accepts_the_tokens_oauth2_proxy_asks_for_and_cannot_write_the_keys():
    """The same issuer and client on both sides, or every sign-in is refused; the keys read-only in the app,
    or a flaw in the app would let it accept tokens of its own; the copy reaches Pocket ID and nothing else."""
    compose = (DEPLOY / "compose.yaml").read_text(encoding="utf-8")
    blocks = dict(re.findall(r"^  ([a-z0-9-]+):[^\n]*\n(    (?:.*\n    |\n)+)", compose, re.M))
    app, proxy, copy = blocks["xerscope"], blocks["oauth2-proxy"], blocks["issuer-keys"]
    settings = dict(re.findall(r"^\s+(XERSCOPE_ISSUER|XERSCOPE_ISSUER_KEYS|XERSCOPE_OIDC_CLIENT_ID): (\S+)", app, re.M))
    assert re.search(r"--oidc-issuer-url=https://\$\{XERSCOPE_AUTH_HOST\b", proxy)
    assert re.search(r"--client-id=\$\{XERSCOPE_OIDC_CLIENT_ID\b", proxy)
    assert settings == {
        "XERSCOPE_ISSUER": "https://${XERSCOPE_AUTH_HOST}",
        "XERSCOPE_OIDC_CLIENT_ID": "${XERSCOPE_OIDC_CLIENT_ID}",
        "XERSCOPE_ISSUER_KEYS": "/issuer/jwks.json",
    }
    assert re.findall(r"- (issuer-keys:\S+)", compose) == ["issuer-keys:/issuer", "issuer-keys:/issuer:ro"]
    assert "issuer-keys:/issuer:ro" in app and "networks: [identity]" in copy
