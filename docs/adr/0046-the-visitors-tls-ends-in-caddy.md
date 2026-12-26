# ADR-0046: The visitor's TLS ends in our Caddy, not in tailscaled

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-24 |
| Scope | `deploy/` (`tailscale-serve.json`, both Caddyfiles, `compose.yaml`, `pki.sh`, `ci/`), `scripts/signed_in.py`, the `deploy` and `signed-in` CI jobs |
| Sources | the maintainer's requirement of 2026-12-24; OWASP ASVS 5.0.0 12.1.1, 12.1.2, 12.2.1, 12.2.2, 12.3.3, 12.3.4; Tailscale v1.106.6 and Caddy v2.11.9 sources; letsencrypt.org/docs/rate-limits; ANSSI-PA-066 v3 (R8, R11, p. 16); ANSSI SDE-NT-35 v1.2 (R20) |

## Context

Until now Funnel's traffic ended its TLS in tailscaled: Tailscale's software, on the host, held the certificate's key and
read every request and answer before handing them to Caddy over a second TLS connection (ADR-0025, ADR-0031). The maintainer
requires that Tailscale cannot see the encrypted traffic on the server: HTTPS from the application out, decrypted on the
reader's computer only. Funnel stays.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Keep TLS in tailscaled | none | the requirement is not met |
| Drop Funnel, publish 443 on the router | a port open at home, the public address shown, a name of our own | refused: Funnel stays |
| Funnel, `TerminateTLS` in Serve | none | the same as today: tailscaled holds the key |
| **Funnel, raw TCP to Caddy behind a PROXY protocol header; each Caddy holds its certificate (chosen)** | two folders to keep, Let's Encrypt reached by Caddy, the certificate ours to watch | what Tailscale still can do, below |

## Decision

- `tailscale-serve.json` asks for `TCPForward` to `127.0.0.1:8080` with PROXY protocol version 2, on 443 for Funnel. Never
  `HTTPS` nor `TerminateTLS`, which make tailscaled obtain a certificate. Port 8080 is claimed the same way, not opened to
  Funnel: in userspace mode a tailnet peer dialling a port Serve does not claim reaches `127.0.0.1`
  (`wgengine/netstack/netstack.go:1816`) and could write its own header.
- Each Caddy gets the certificate of its node's name from Let's Encrypt by tls-alpn-01 on the port it listens on. The issuer
  is written out: for a `*.ts.net` name with none, Caddy asks tailscaled for the certificate
  (`modules/caddyhttp/autohttps.go`, `isTailscaleDomain`).
- The PROXY header is required (`fallback_policy require`, no `allow` line). `{client_ip}` is the address it gives;
  `trusted_proxies` and `Connection: close`, which answered for a connection tailscaled shared between visitors, are removed.
- HTTP/1.1 stays the only protocol, for another reason: the WebSocket origin check reads the `Upgrade` header, which HTTP/2
  does not send; Funnel carries no UDP.
- The certificate, its key and the ACME account live in `caddy-data/app` and `caddy-data/auth` on the host, owned by 65532,
  mode 700, each mounted by its Caddy alone. Let's Encrypt gives 5 certificates per name per 7 days: a restart must not ask.
- Both Caddys speak TLS 1.3 only (`protocols tls1.3`; ASVS 12.1.1 and ANSSI accept 1.2, and prefer 1.3), with a P-384 key.
  The key exchange is the hybrid post-quantum X25519MLKEM768 when the browser has it, else X25519 or P-256 (Caddy's
  defaults): requiring it would shut out the browsers that do not have it yet.
- No session ticket. ANSSI SDE-NT-35 R20 bounds a ticket to 24 hours; Go announces 7 days (`crypto/tls`,
  `maxSessionTicketLifetime`), and Caddy, which changes the key every 12 hours and keeps 4, takes one for 36 to 48 hours.
  The Caddyfile has no setting for it, only the JSON has (`apps.tls.session_tickets.disabled`). `deploy/caddy/notickets/` is
  a config adapter, Caddy's documented extension point: the standard Caddyfile adapter, then that setting. It refuses a
  file without TLS, and `compose.yaml` names it, so a Caddy built without it does not start. The JSON written by hand
  (two large files to rewrite) and an edit by a shell at each start (a failure to catch by hand) were refused.
- `pki.sh` makes three certificates, no longer five: tailscaled is not a TLS client of the stack, so it no longer needs the
  internal CA (12.3.4).

## Consequences

- tailscaled and the Funnel relay carry bytes they cannot read. Tailscale still sees the two names, the visitors'
  addresses, times and sizes.
- That tailscaled cannot read holds by configuration, not by construction. It holds no key of the certificate Caddy serves,
  but it runs on this host, holds the node key and receives all of port 443: a modified tailscaled, or one reconfigured
  (`HTTPS` in Serve through its local API), can get its own certificate for the name (`feature/acme/cert.go`) and end the
  TLS there, with nobody led elsewhere. It would show in Certificate Transparency; an unmodified tailscaled also leaves
  files in `/var/lib/tailscale/certs`, which the checklist of docs/deploy.md looks for.
- Tailscale runs the DNS of `ts.net`: it could have a certificate issued for these names and lead visitors elsewhere, and so
  could whoever steals a node key (`tailscale-state`). A CAA record cannot tie issuance to our account: the zone is not ours.
  This is an active attack, visible in Certificate Transparency, no longer a silent reading: "Watching the certificates" below.
- A compromised tailscaled could still give Caddy a false visitor address, as before.
- Caddy faces the Internet's bytes: handshake and headers in 10 s, idle connections closed after 1 minute, 256 MB of memory.
  No limit of connections per address; tailscaled had none either.
- Caddy reaches Let's Encrypt: a second way out of the stack.
- A renewal that keeps failing is a line in Caddy's log: the daily check below tells it.
- ECH would hide the server name; it needs a DNS record in `ts.net`, which is not ours (12.1.5, level 3, open).
- One physical machine holds the reverse proxy, the web application and tailscaled. ANSSI-PA-066 (p. 17) advises against
  a web server and a reverse proxy on one machine, and R11 asks that virtualised services on one machine have the same
  needs and exposure. Accepted: this deployment is one machine, its containers are not a physical separation, and whoever
  takes the host has everything. What Caddy does give is the protocol break by a relay we control (R8).
- TLS 1.3 only shuts out Internet Explorer, browsers of before 2018-2020 (list in docs/deploy.md §7) and a company proxy that
  inspects traffic in TLS 1.2. Without session tickets, each new connection makes a full handshake.
- The adapter is about 25 lines of Go of ours, compiled again at each Caddy release.

## Requiring the hybrid key exchange (2026-12-24)

Caddy can be told to offer X25519MLKEM768 alone. Who it would cut off, from the makers' own notes (read, not tried with
these browsers; no count of this deployment's readers exists):

| Browser | Has X25519MLKEM768 from | Source |
|---|---|---|
| Chrome, desktop | 131 | security.googleblog.com, "A new path for Kyber on the web", 2024-09-13 |
| Firefox | 132; on Android 145 | firefox.com release notes, 132.0 and Android 145.0 |
| Safari, and the browsers of iPhone and iPad, which use the system's TLS | iOS 26, iPadOS 26, macOS 26 | support.apple.com/en-us/122756 |

Required, it would refuse every iPhone and iPad not yet on iOS 26, every Safari before macOS 26, and any browser older
than the table's: browsers that open the app today. The maintainer's rule keeps them ("unless it cuts off up-to-date
readers"), on the judgement that a device held back on its earlier system is one of them. The hybrid stays first, with
X25519 and P-256 after it.

## The hops inside the stack (2026-12-24)

"TLS 1.3 only wherever the component allows it", each server asked with `openssl s_client -tls1_2` on the real programs:

| Server, its client | Answers TLS 1.2 | How |
|---|---|---|
| oauth2-proxy, for Caddy | no | `--tls-min-version=TLS1.3` |
| the session store, for oauth2-proxy | no | `--tls-protocols TLSv1.3` |
| Pocket ID, for caddy-auth, oauth2-proxy, issuer-keys | no | its own code; issuer-keys asks for 1.3 too. CI checks all three servers |
| the logs machine's rsyslogd, for the app machine's | no | `tls.prioritystring` in `deploy/logs/` (GnuTLS) |
| **the app, for Caddy** | **yes** | no setting: Streamlit 1.67 hands uvicorn the certificate and key only, and Python sets the floor at 1.2 over OpenSSL's own configuration. The two ends negotiate 1.3 |

The app's hop could be forced by replacing a function inside uvicorn before Streamlit starts it, or by launching
uvicorn ourselves: not done, an upgrade could undo the first without a word. Caddy has no setting for the oldest
version it asks of an upstream. The network holds Caddy, oauth2-proxy and the app alone, with no way out.

## Watching the certificates (2026-12-24)

Two silences: a renewal that keeps failing is a line of Caddy's (`could not get certificate from issuer`, certmagic
`config.go`, retried for 30 days), and a certificate somebody else had issued shows only in Certificate Transparency.

| For the renewals | Limit |
|---|---|
| Mail on Caddy's message, on the logs machine | a changed wording at a new release disarms it without a sign |
| **Mail on the lifetime left, read from the files (chosen)** | once a day |

A share of the lifetime and not a number of days: Let's Encrypt shortens it (64 days on 2027-02-10, 45 on 2028-02-16,
its post of 2025-12-02). A public certificate under a quarter left is a problem (Caddy renews at a third, certmagic
`maintain.go`); one of `pki.sh` under 30 days.

| For Certificate Transparency | Cost | Limit |
|---|---|---|
| A hosted monitor with an account | an account to keep | its own mail, apart from the stack's alerts |
| Our own reader of every log (SSLMate certspotter) | about 16 MB/s of download (estimated from 25 s on 84 logs, 2026-12-24) | refused for two names |
| **One question a day to Cert Spotter's API (chosen)** | nothing; no account for personal use, one key to keep otherwise | what its index holds, a day late; SSLMate sees our address ask for the two names |
| crt.sh | nothing | answered 502 on every try of that day |

- The comparison is by public key (`pubkey_sha256`), which the API's documentation asks for; never by serial number.
- Our keys: those of the certificates in `caddy-data/`, kept in `caddy-data/known-keys` across renewals.
- A search that fails, is limited, is truncated or does not show our own current certificate is `could not look`,
  never `ok`; so is any error of the script. `receive.conf` mails on `problem` and on `could not look`, the same day;
  `silence.sh` mails on the third day without an `ok`, which covers a script that no longer runs and the logs transport.

Limits: whoever is root on the app's machine can write a false `ok`; nobody watches the logs machine; a certificate
is seen once the search has indexed it, and a day later at most after that.

## Verification

`tests/test_certificates.py` runs `deploy/logs/certificates.py` on certificates made with exact dates and a search that
answers as the API documents: each threshold a second on each side, an unknown key on a first and a second page, each
way a search fails. `tests/test_logs.py` runs both rsyslogd: `problem` and `could not look` mail once, `ok` does not, no `ok` on the third
day mails, a visitor's words in a line of Caddy's do not stand for `ok`. Not run: a real mail server, cron, our own names
in Cert Spotter.

CI (`deploy` and `signed-in` jobs) runs the stack behind HAProxy in TCP mode, which writes the header as tailscaled does,
with Pebble, Let's Encrypt's test server, validating each name through that relay: the certificates are issued, a connection
without a header is refused, a forged `X-Forwarded-For` is not believed, another or no server name gets no certificate, a
restart orders nothing, TLS 1.2 is refused, no session ticket is given, and the passkey sign-in works in Chromium.

HAProxy is in CI only, in Tailscale's place: a Funnel node needs the key of a real tailnet. The Caddy that stood there
before opened the visitor's TLS, which is what this decision ends. HAProxy forwards the bytes unopened, behind the same
PROXY protocol v2 header; the Caddy release forwards no raw TCP without one more module. Nothing of HAProxy runs on a host.

Run on 2026-12-24 outside CI, with Tailscale v1.106.6's own ingress and TCP forwarding code in a Go test (no tailnet): the
certificate issued through it, none of the path, a cookie or a header found in the bytes it carried, a renewal under traffic
without a failed request. On both nodes, the memory of the process running that code held neither the private key Caddy
serves with, nor the path, nor the cookie; the same search finds them in Caddy's memory, and finds a word sent in clear in
both. Run it again when Tailscale is bumped.

**Only the real host proves** that the Funnel relay lets the challenge through for a first issuance on a `ts.net` name:
Tailscale's own code uses tls-alpn-01 there at renewals (`feature/acme/cert.go`). docs/deploy.md §7 gives the way back.
