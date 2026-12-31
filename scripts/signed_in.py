"""The remote stack as a reader meets it: passkey sign-in, who may read, sign out (ADR-0031).

Every other check stops at the sign-in page, because CI has no passkey. This one has a browser with a virtual
WebAuthn authenticator. It makes the administrator of a new Pocket ID, the client of oauth2-proxy and two
readers, one in the readers file (by its ``sub``) and one not, then checks that:

- the listed reader signs in with a passkey and reads the app;
- the other one is refused by oauth2-proxy, although their passkey is good;
- a request without a session is sent to sign in, whatever identity its headers claim;
- the page's WebSocket opens from the app's own origin only;
- with a reader's cookies, oauth2-proxy's other pages answer 404, however their address is encoded, and no
  answer gives the ID token or names the reader;
- Pocket ID keeps no session once it has sent the reader to the app: its account page asks to sign in;
- after Sign out, the same browser signs in again;
- the page a refused reader gets prints no version and its script is not blocked by the policy;
- every cookie is Secure, HttpOnly, SameSite and tied to its host, but the ones of ``COOKIES_APART``;
- restarting the session store and the app, which signs everybody out, closes a page already open;
- an address oauth2-proxy refuses as a redirect leaves no secret prefix in its log;
- once signed out, with the button or by typing the address, a copy of the reader's cookies reads nothing:
  oauth2-proxy holds the session and has deleted it;
- a restart of the session store brings no session back, nor does the next sign-in;
- with the session store stopped, a reader's cookies open nothing;
- a login code of 10 minutes has 12 characters, as one of 20 does;
- no container's log holds a prefix, a login code, the client's secret or a session cookie;
- with oauth2-proxy stopped, the app answers nobody;
- a session in use ends when its cookie does: the two services restarted with a cookie of one minute, in a copy
  of compose.yaml, the reader is sent to sign in after it.

Run from deploy/, the stack up with ci/compose.edge.yaml (.github/workflows/signed-in.yml): each public name's
TLS ends in its Caddy, the certificate Pebble's:

    uv run python ../scripts/signed_in.py

Exit status 0 when every check holds, 1 otherwise; each check prints one line.
"""

import argparse
import base64
import hashlib
import json
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

READER, OTHER = "ci-reader", "ci-other"
PORTS = {"app": 8443, "auth": 9443}  # of the runner, deploy/ci/compose.edge.yaml
PEBBLE = "https://127.0.0.1:15000"  # its management API: the root and intermediate of this run
PEBBLE_API_CA = "ci/pebble.minica.pem"  # copied out of its image (deploy/ci/compose.edge.yaml)
ROOM = 120  # requests of the last minute a page may be opened after: a first visit makes 170, the nodes allow 300
WAIT = 60_000  # milliseconds for a page to show what is expected
# Under the prefix's oauth2/: the pages a reader does not need, and addresses that Caddy's decoded and cleaned path
# takes for others than oauth2-proxy's router, which reads them encoded (v7.15.6 oauthproxy.go, UseEncodedPath).
CLOSED_PAGES = (
    "userinfo",
    "auth",
    "none",
    "static/x",
    "static%2Fx",
    "auth%2F..%2Fstatic%2Fx",
    "userinfo%2F..%2Fstatic%2Fx",
    "x/%2e%2e/static/x",
    "x%2F..%2Fsign_in",
    "x%2F..%2Fstart",
    "x%2F..%2Fsign_out",
    "x%2F..%2Fcallback",
)
OPEN_PAGES = {"start": 302, "static/css/bulma.min.css": 200}  # of the pages Caddy passes on
IDENTITY_HEADERS = ("authorization:", "x-auth-request", "gap-auth")

# What a cookie may lack, and why (OWASP ASVS 5.0.0 3.3.1 to 3.3.4).
COOKIES_APART = {
    "_streamlit_xsrf": {"host", "http_only"},  # Streamlit's page reads it to send it back: its purpose
    "__Secure-reauthentication_token": {"host"},  # named by Pocket ID; Secure and HttpOnly
    "locale": {"secure", "host", "http_only"},  # Pocket ID's language, "en": written by its page
}


@dataclass
class Stack:
    """The two public names, their secret entries, and what must never be in a log."""

    app: str = field(default_factory=lambda: os.environ["XERSCOPE_HOST"])
    auth: str = field(default_factory=lambda: os.environ["XERSCOPE_AUTH_HOST"])
    prefix: str = field(default_factory=lambda: os.environ["XERSCOPE_PATH"])
    entry: str = field(default_factory=lambda: os.environ["XERSCOPE_AUTH_PATH"])
    client: str = field(default_factory=lambda: os.environ["XERSCOPE_OIDC_CLIENT_ID"])
    secrets: set[str] = field(default_factory=set)
    requests: dict[str, list[float]] = field(default_factory=dict)
    root: str = ""  # the root of the certificates the two Caddy serve, PEM

    @property
    def app_url(self) -> str:
        return f"https://{self.app}/{self.prefix}/"

    def entry_url(self, path: str) -> str:
        return f"https://{self.auth}/{self.entry}/{path}"

    def count(self, request) -> None:
        """Remember when each host was asked, for ``wait_for_room``."""
        self.requests.setdefault(urlsplit(request.url).hostname, []).append(time.monotonic())

    def wait_for_room(self) -> None:
        """Wait until both nodes can take a page within their limit: every visitor here has the same address."""
        while max((self._last_minute(times) for times in self.requests.values()), default=0) > ROOM:
            time.sleep(1)

    @staticmethod
    def _last_minute(times: list[float]) -> int:
        return sum(moment > time.monotonic() - 61 for moment in times)


def of_pebble(path: str) -> str:
    """Return a certificate Pebble holds, PEM: ``roots/0`` or ``intermediates/0``, new at each of its starts."""
    context = ssl.create_default_context(cafile=PEBBLE_API_CA)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    with urllib.request.urlopen(f"{PEBBLE}/{path}", context=context, timeout=20) as answer:
        return answer.read().decode("ascii")


def key_of(certificate: str) -> str:
    """Return the hash Chromium knows a certificate's key by: WebAuthn works on a trusted certificate only."""
    public = subprocess.run(
        ["openssl", "x509", "-pubkey", "-noout"], input=certificate.encode(), check=True, capture_output=True
    )
    lines = public.stdout.decode().split("-----")[2]
    return base64.b64encode(hashlib.sha256(base64.b64decode(lines)).digest()).decode()


def connection(stack: Stack, name: str) -> ssl.SSLSocket:
    """Return a TLS connection to a node (``app`` or ``auth``), its certificate checked against Pebble's root."""
    context = ssl.create_default_context(cadata=stack.root)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    plain = socket.create_connection(("127.0.0.1", PORTS[name]), timeout=20)
    return context.wrap_socket(plain, server_hostname={"app": stack.app, "auth": stack.auth}[name])


def wait_for_certificates(stack: Stack) -> None:
    """Wait until both Caddy serve the certificate of their name (a first failure is retried after a minute)."""
    for name in PORTS:
        deadline = time.monotonic() + 150
        while True:
            try:
                with connection(stack, name):
                    break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(2)


def new_visitor(browser, stack: Stack):
    """Open a page with an authenticator of its own: one person, with one device."""
    context = browser.new_context()
    context.set_default_timeout(WAIT)
    context.on("request", stack.count)
    page = context.new_page()
    devtools = context.new_cdp_session(page)
    devtools.send("WebAuthn.enable")
    options = {
        "protocol": "ctap2",
        "transport": "internal",
        "hasResidentKey": True,
        "hasUserVerification": True,
        "isUserVerified": True,
        "automaticPresenceSimulation": True,
    }
    devtools.send("WebAuthn.addVirtualAuthenticator", {"options": options})
    return page


def pocket_id(page, method: str, path: str, body: dict) -> dict:
    """Call Pocket ID's API from the administrator's own page, as its admin pages do."""
    script = """async ([method, path, body]) => {
        const headers = {"Content-Type": "application/json"};
        const answer = await fetch(path, {method, headers, body: JSON.stringify(body)});
        return [answer.status, await answer.text()];
    }"""
    status, text = page.evaluate(script, [method, path, body])
    if status >= 300:
        raise RuntimeError(f"{method} {path}: {status} {text[:300]}")
    return json.loads(text or "{}")


def make_admin(page, stack: Stack) -> None:
    """Make the first account, the administrator's, with a passkey (docs/deploy.md §3, first start)."""
    page.goto(stack.entry_url("setup"))
    for label, text in {"First name": "Ci", "Last name": "Admin", "Username": "ci-admin"}.items():
        page.get_by_label(label).fill(text)
    page.get_by_label("Email").fill("ci-admin@example.com")
    page.get_by_role("button", name="Sign Up").click()
    page.get_by_role("button", name="Add Passkey").click()
    page.get_by_text("Added on").wait_for()


def make_client(page, stack: Stack, secret: str) -> None:
    """Declare oauth2-proxy to Pocket ID as the guide says: PKCE, one exact callback, the passkey every time."""
    client = {
        "id": stack.client,
        "name": "xerscope",
        "callbackURLs": [f"{stack.app_url}oauth2/callback"],
        "pkceEnabled": True,
        "requiresReauthentication": True,
    }
    pocket_id(page, "POST", "/api/oidc/clients", client)
    pocket_id(page, "POST", f"/api/oidc/clients/{stack.client}/secrets", {"secret": secret})


def login_code(page, stack: Stack, name: str) -> tuple[str, str]:
    """Make a reader's account; return its id (the token's ``sub``) and its one-time login code of 20 minutes."""
    account = {"username": name, "firstName": name, "email": f"{name}@example.com", "emailVerified": True}
    user = pocket_id(page, "POST", "/api/users", account)["id"]
    code = pocket_id(page, "POST", f"/api/users/{user}/one-time-access-token", {"ttl": 1200})["token"]
    stack.secrets.add(code)
    return user, code


def enrol(page, stack: Stack, code: str) -> None:
    """Open the login link and add a passkey, as a new reader does."""
    page.goto(stack.entry_url(f"lc/{code}"))
    page.get_by_role("button", name="Add Passkey").first.click()
    page.get_by_text("Added on").wait_for()


def sign_in(page, stack: Stack) -> int:
    """Open the app, sign in with the passkey; return the status oauth2-proxy gives to the callback."""
    page.goto(stack.app_url)
    page.get_by_role("button", name="Sign in").click()  # the passkey
    page.get_by_text("wants to access").wait_for()  # then, the first time, what the app may know
    with page.expect_response(lambda answer: "/oauth2/callback" in answer.url) as answered:
        page.get_by_role("button", name="Sign in").click()
    return answered.value.status


def refused(page, stack: Stack, check) -> None:
    """Sign in outside the readers file: 403 on a page that keeps to the policy and names no version (13.4.6)."""
    blocked = []
    page.on("console", lambda line: blocked.append(line.text) if "Content Security Policy" in line.text else None)
    status = sign_in(page, stack)
    check(f"a passkey outside the readers file: {status} at the callback, 403 expected", status == 403)
    page.wait_for_load_state()
    page.wait_for_timeout(1000)  # its script is inline: a refusal is in the console by then
    check(f"the refusal page: nothing blocked by the policy: {blocked[:1]}", not blocked)
    text = page.locator("body").inner_text()
    check("the refusal page names no version of oauth2-proxy", "version" not in text.lower())


def app_text(page) -> str:
    """Return the text of the app once it has drawn a page or its refusal."""
    page.locator("[data-testid=stSidebar], [data-testid=stAlert]").first.wait_for()
    page.wait_for_timeout(2000)
    return page.locator("body").inner_text()


def send(line: ssl.SSLSocket, stack: Stack, path: str, headers: dict[str, str]) -> str:
    """Send one GET on a connection to the app node; return the head of its answer."""
    lines = [f"GET /{stack.prefix}/{path} HTTP/1.1", f"Host: {stack.app}"]
    lines += [f"{name}: {value}" for name, value in headers.items()]
    line.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
    return line.recv(65536).decode("latin-1").split("\r\n\r\n")[0]


def ask(stack: Stack, path: str, headers: dict[str, str]) -> str:
    """Return the head of the app node's answer to a request no browser would send."""
    with connection(stack, "app") as line:
        return send(line, stack, path, headers)


def status_of(head: str) -> int:
    return int(head.split()[1])


def websocket_headers(cookies: str, origin: str | None) -> dict[str, str]:
    """Return the headers of the page's WebSocket handshake with a reader's cookies, asked from ``origin``."""
    headers = {
        "Connection": "Upgrade",
        "Upgrade": "websocket",
        "Sec-WebSocket-Version": "13",
        "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode(),
        "Cookie": cookies,
    }
    return headers | ({"Origin": origin} if origin else {})


def handshake(stack: Stack, cookies: str, origin: str | None) -> int:
    """Return the status of the page's WebSocket handshake with a reader's cookies, asked from ``origin``."""
    return status_of(ask(stack, "_stcore/stream", websocket_headers(cookies, origin)))


def is_closed(line: ssl.SSLSocket, seconds: float) -> bool:
    """Return whether the other end closes this connection within ``seconds``."""
    deadline = time.monotonic() + seconds
    while (left := deadline - time.monotonic()) > 0:
        line.settimeout(left)
        try:
            if not line.recv(65536):
                return True
        except TimeoutError:
            break
        except OSError:
            return True
    return False


def cookie_faults(cookie: dict) -> set[str]:
    """Return what a cookie of the browser lacks, but what ``COOKIES_APART`` lets it lack."""
    kept = {
        "secure": cookie["secure"],
        "http_only": cookie["httpOnly"],
        "same_site": cookie["sameSite"] in ("Lax", "Strict"),
        "host": cookie["name"].startswith("__Host-") and cookie["path"] == "/",
    }
    return {name for name, is_kept in kept.items() if not is_kept} - COOKIES_APART.get(cookie["name"], set())


def without_a_session(stack: Stack, check) -> None:
    """Check that claimed identities open nothing."""
    for claimed in ({}, {"X-Auth-Request-Email": f"{READER}@example.com", "Authorization": "Bearer x"}):
        head = ask(stack, "", claimed)
        is_sent = status_of(head) == 302 and f"/{stack.prefix}/oauth2/start" in head
        check(f"without a session, {'claiming a reader' if claimed else 'no claim'}: sent to sign in", is_sent)


def files_of(stack: Stack, cookies: str, expected: int, check, moment: str) -> None:
    """Check what the app answers to plain requests made with a reader's cookies (ASVS 5.0.0 7.4.1)."""
    for path in ("", "favicon.png"):
        status = status_of(ask(stack, path, {"Cookie": cookies}))
        check(f"{moment}, /{path} with the reader's cookies: {status}, {expected} expected", status == expected)


def gives_identity(head: str) -> bool:
    """Return whether an answer's head carries the reader's name or token."""
    return any(line.lower().startswith(IDENTITY_HEADERS) for line in head.split("\r\n"))


def closed_pages(stack: Stack, cookies: str, check, moment: str) -> None:
    """Check oauth2-proxy's pages as a browser reaches them: none names the reader (ASVS 5.0.0 7.4.1)."""
    for path, expected in (OPEN_PAGES | dict.fromkeys(CLOSED_PAGES, 404)).items():
        head = ask(stack, f"oauth2/{path}", {"Cookie": cookies})
        status, is_named = status_of(head), gives_identity(head)
        sentence = f"{moment}, /oauth2/{path}: {status}, {expected} expected, identity in the headers: {is_named}"
        check(sentence, status == expected and not is_named)


def cookies_of(page, stack: Stack) -> tuple[list[dict], str]:
    """Return the app's cookies of a browser, as it holds them and as the Cookie header it sends."""
    own = [cookie for cookie in page.context.cookies() if cookie["domain"].lstrip(".") == stack.app]
    return own, "; ".join(f"{cookie['name']}={cookie['value']}" for cookie in own)


def identity_session_is_over(page, stack: Stack, check) -> None:
    """Check that Pocket ID's session ended with the redirect to the app (ADR-0031, ASVS 5.0.0 7.4.1)."""
    names = {cookie["name"] for cookie in page.context.cookies(f"https://{stack.auth}/")}
    check(f"Pocket ID keeps no session cookie: {sorted(names)}", "__Host-access_token" not in names)
    stack.wait_for_room()
    account = page.context.new_page()
    account.goto(stack.entry_url("settings/account"))
    account.wait_for_timeout(5000)
    path = urlsplit(account.url).path
    check(f"Pocket ID's account page asks to sign in: {path}", path.startswith("/login"))
    account.close()


def signs_in_again(page, stack: Stack, check, moment: str) -> None:
    """Check that the browser whose session ended signs in again, and again keeps no session at Pocket ID."""
    stack.wait_for_room()
    page.goto(stack.app_url)
    page.get_by_role("button", name="Sign in").click()  # the passkey; the consent was given the first time
    text = app_text(page)
    names = {cookie["name"] for cookie in page.context.cookies(f"https://{stack.auth}/")}
    check(f"{moment}, the same browser signs in again", "Overview" in text)
    check("and Pocket ID keeps no session cookie", "__Host-access_token" not in names)


def sign_out_typed(page, stack: Stack, check) -> None:
    """Check that signing out by the address, unknown to the app, ends a copy of the cookies too (7.4.1)."""
    _, line = cookies_of(page, stack)
    files_of(stack, line, 200, check, "signed in again")
    ask(stack, "oauth2/sign_out", {"Cookie": line})
    files_of(stack, line, 302, check, "after /oauth2/sign_out typed")


def everybody_signed_out(page, stack: Stack, check) -> None:
    """Check the command of docs/deploy.md §7 that signs everybody out: it closes a page already open (7.4.1).

    The store's restart alone would not: an open page talks to the app alone.
    """
    _, cookies = cookies_of(page, stack)
    with connection(stack, "app") as line:
        head = send(line, stack, "_stcore/stream", websocket_headers(cookies, f"https://{stack.app}"))
        check(f"a page is left open: {status_of(head)}, 101 expected", status_of(head) == 101)
        subprocess.run(["docker", "compose", "restart", "sessions", "xerscope"], check=True, capture_output=True)
        check("after the restart of the store and the app, the open page is closed", is_closed(line, 10))
    wait = ["docker", "compose", "up", "-d", "--no-deps", "--wait", "--wait-timeout", "180", "xerscope"]
    subprocess.run(wait, check=True, capture_output=True)
    files_of(stack, cookies, 302, check, "after the restart of the store and the app")
    signs_in_again(page, stack, check, "after the restart of the store and the app")


def refused_redirects(stack: Stack, check) -> None:
    """Ask for addresses oauth2-proxy refuses as a redirect, and logs (v7.15.6 pkg/app/redirect/validator.go).

    Each holds the secret prefix: ``leaks`` then reads the logs.
    """
    for page in ("sign_in", "start", "sign_out", "callback"):
        ask(stack, f"oauth2/{page}?x=/../auth", {})
    for path in ("/x", "x//y", "x/./y", "x/%2e%2e/y"):
        head = ask(stack, path, {})
        sent_to = dict(line.split(": ", 1) for line in head.split("\r\n")[1:]).get("Location", "")
        status = status_of(ask(stack, sent_to.removeprefix(f"/{stack.prefix}/"), {})) if sent_to else 0
        check(f"without a session, /{path}: sent to sign in, then {status}, 302 expected", status == 302)


def store_restarted(page, stack: Stack, check) -> str:
    """Check that no session outlives the store's restart, not even once its reader signs in again.

    Return the Cookie header of the reader's new session.
    """
    _, old = cookies_of(page, stack)
    subprocess.run(["docker", "compose", "restart", "sessions"], check=True, capture_output=True)
    time.sleep(3)
    files_of(stack, old, 302, check, "after the session store's restart")
    signs_in_again(page, stack, check, "after the session store's restart")  # its old cookie goes with the callback
    files_of(stack, old, 302, check, "the reader signed in again, a copy from before the restart")
    return cookies_of(page, stack)[1]


def signed_in(page, stack: Stack, check) -> None:
    """Check what the listed reader gets, then that signing out ends it for a copy of the cookies too."""
    status = sign_in(page, stack)
    text = app_text(page)
    check(f"the listed reader reads the app (callback {status})", status == 302 and "Overview" in text)
    cookies = page.context.cookies()
    faults = {cookie["name"]: cookie_faults(cookie) for cookie in cookies}
    check(f"cookies {sorted(faults)}: {[item for item in faults.items() if item[1]]}", not any(faults.values()))
    own, line = cookies_of(page, stack)
    stack.secrets.update(cookie["value"] for cookie in cookies if cookie["httpOnly"])
    origins = {
        f"https://{stack.app}": 101,
        f"http://{stack.app}": 403,
        f"https://{stack.auth}": 403,
        "https://localhost": 403,
        "https://elsewhere.example": 403,
        "null": 403,
        None: 403,
    }
    for origin, expected in origins.items():
        status = handshake(stack, line, origin)
        check(f"WebSocket from {origin}: {status}, {expected} expected", status == expected)
    files_of(stack, line, 200, check, "signed in")
    closed_pages(stack, line, check, "signed in")
    identity_session_is_over(page, stack, check)
    with page.context.expect_page() as opened:  # the link opens a tab of its own
        page.get_by_role("link", name="Sign out").click()
    opened.value.wait_for_load_state()
    left = {cookie["name"] for cookie in page.context.cookies(stack.app_url)}
    check(f"Sign out leaves no session cookie: {sorted(left)}", "__Host-xerscope" not in left)
    stack.wait_for_room()
    files_of(stack, line, 302, check, "after Sign out")  # sent to sign in: oauth2-proxy deleted the session
    closed_pages(stack, line, check, "after Sign out")
    copy = page.context.browser.new_context()
    copy.on("request", stack.count)
    copy.add_cookies(own)
    replay = copy.new_page()
    replay.goto(stack.app_url)
    replay.wait_for_timeout(15_000)
    shown = replay.locator("body").inner_text()
    check(f"after Sign out, a copy of the cookies reads nothing: {shown[:80]!r}", "Overview" not in shown)


def leaks(stack: Stack) -> list[str]:
    """Return the lines of the containers' logs that hold a value they must never hold."""
    logs = subprocess.run(["docker", "compose", "logs", "--no-color"], check=True, capture_output=True).stdout.decode()
    # the values themselves are not printed: this output is a public log too
    return [line.split("|")[0].strip() for line in logs.splitlines() if any(value in line for value in stack.secrets)]


def sign_in_stopped(stack: Stack, cookies: str, check) -> None:
    """Check that the app is out of reach, not open, while the session store, then oauth2-proxy, is down."""
    subprocess.run(["docker", "compose", "stop", "sessions"], check=True, capture_output=True)
    files_of(stack, cookies, 302, check, "session store stopped")
    subprocess.run(["docker", "compose", "stop", "oauth2-proxy"], check=True, capture_output=True)
    for path in ("", "_stcore/health", "_stcore/host-config", "static/x.js", "media/x.csv"):
        status = status_of(ask(stack, path, {}))
        check(f"oauth2-proxy stopped, /{path}: {status}, 502 expected", status == 502)


def shortened(compose: str) -> str:
    """Return compose.yaml with a session cookie of one minute in place of its 8 hours."""
    if compose.count("--cookie-expire=8h ") != 1:
        raise ValueError("compose.yaml: one --cookie-expire=8h expected")
    return compose.replace("--cookie-expire=8h ", "--cookie-expire=1m ")


def session_expires(page, stack: Stack, check) -> None:
    """Check that use does not extend a session past its cookie (ASVS 5.0.0 7.3.2), one minute standing for 8 h."""
    short = Path("compose.expiry.yaml")
    short.write_text(shortened(Path("compose.yaml").read_text(encoding="utf-8")), encoding="utf-8")
    up = ["docker", "compose", "up", "-d", "--wait", "--wait-timeout", "180", "sessions", "oauth2-proxy"]
    environment = os.environ | {"COMPOSE_FILE": f"{short}:ci/compose.edge.yaml"}
    try:
        subprocess.run(up, env=environment, check=True, capture_output=True)
    finally:
        short.unlink()  # read by now; left in deploy/, it could be committed
    deadline = time.monotonic() + 60
    while status_of(ask(stack, "", {})) != 302 and time.monotonic() < deadline:  # until oauth2-proxy listens
        time.sleep(2)
    page.context.clear_cookies()
    signs_in_again(page, stack, check, "with a cookie of one minute")
    signed = time.monotonic()
    _, cookies = cookies_of(page, stack)
    files_of(stack, cookies, 200, check, "within the cookie's minute")
    while time.monotonic() - signed < 70:  # asked all along: what ends the session is not idleness
        ask(stack, "", {"Cookie": cookies})
        time.sleep(10)
    files_of(stack, cookies, 302, check, "after the cookie's minute, in use all along")


def run(browser, stack: Stack, client_secret: str, readers: Path, check) -> None:
    """Play the whole visit, in order."""
    without_a_session(stack, check)
    admin = new_visitor(browser, stack)
    make_admin(admin, stack)
    make_client(admin, stack, client_secret)
    accounts = {name: login_code(admin, stack, name) for name in (READER, OTHER)}
    asked = f"/api/users/{accounts[OTHER][0]}/one-time-access-token"
    brief = pocket_id(admin, "POST", asked, {"ttl": 600})["token"]  # the release makes 6 (deploy/pocket-id/Dockerfile)
    check(f"a login code of 10 minutes: {len(brief)} characters, 12 expected", len(brief) == 12)
    readers.write_text(f"{accounts[READER][0]}\n", encoding="ascii")  # written in place: oauth2-proxy watches it
    people = {}
    for name, (_, code) in accounts.items():
        stack.wait_for_room()
        people[name] = new_visitor(browser, stack)
        enrol(people[name], stack, code)
    stack.wait_for_room()
    refused(people[OTHER], stack, check)
    stack.wait_for_room()
    signed_in(people[READER], stack, check)
    signs_in_again(people[READER], stack, check, "after Sign out")
    sign_out_typed(people[READER], stack, check)
    signs_in_again(people[READER], stack, check, "after /oauth2/sign_out typed")
    everybody_signed_out(people[READER], stack, check)
    cookies = store_restarted(people[READER], stack, check)
    refused_redirects(stack, check)
    held = leaks(stack)
    check(f"no log holds a prefix, a code, a secret or a session cookie: {sorted(set(held))}", not held)
    sign_in_stopped(stack, cookies, check)
    session_expires(people[READER], stack, check)  # last: it restarts the two services it needs


def main() -> int:
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--chromium", help="path of a Chromium executable, when Playwright's own is not installed")
    parser.add_argument("--client-secret", type=Path, default=Path("secrets/oidc_client_secret"), help="its file")
    parser.add_argument("--readers", type=Path, default=Path("readers/emails.txt"), help="the readers file")
    args = parser.parse_args()
    stack = Stack()
    client_secret = args.client_secret.read_text(encoding="ascii")
    stack.secrets |= {stack.prefix, stack.entry, client_secret}
    stack.root = of_pebble("roots/0")
    wait_for_certificates(stack)
    failed = []

    def check(sentence: str, holds: bool) -> None:
        print(f"{'ok   ' if holds else 'FAULT'} {sentence}", flush=True)
        if not holds:
            failed.append(sentence)

    flags = [
        "--no-sandbox",
        "--no-proxy-server",
        f"--ignore-certificate-errors-spki-list={key_of(of_pebble('intermediates/0'))}",
        f"--host-resolver-rules=MAP {stack.app}:443 127.0.0.1:{PORTS['app']}, "
        f"MAP {stack.auth}:443 127.0.0.1:{PORTS['auth']}",
    ]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium, args=flags)
        run(browser, stack, client_secret, args.readers, check)
        browser.close()
    print(f"{len(failed)} fault(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
