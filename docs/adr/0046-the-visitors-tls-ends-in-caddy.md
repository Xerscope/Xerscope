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
  This is an active attack, visible in Certificate Transparency, no longer a silent reading. Watching it is in the backlog.
- A compromised tailscaled could still give Caddy a false visitor address, as before.
- Caddy faces the Internet's bytes: handshake and headers in 10 s, idle connections closed after 1 minute, 256 MB of memory.
  No limit of connections per address; tailscaled had none either.
- Caddy reaches Let's Encrypt: a second way out of the stack.
- A renewal that keeps failing is a line in Caddy's log only (backlog).
- ECH would hide the server name; it needs a DNS record in `ts.net`, which is not ours (12.1.5, level 3, open).
- One physical machine holds the reverse proxy, the web application and tailscaled. ANSSI-PA-066 (p. 16) advises against
  a web server and a reverse proxy on one machine, and R11 asks that virtualised services on one machine have the same
  needs and exposure. Accepted: this deployment is one machine, its containers are not a physical separation, and whoever
  takes the host has everything. What Caddy does give is the protocol break by a relay we control (R8).
- TLS 1.3 only shuts out Internet Explorer, browsers of before 2018-2020 (list in docs/deploy.md §7) and a company proxy that
  inspects traffic in TLS 1.2. Without session tickets, each new connection makes a full handshake.
- The adapter is about 25 lines of Go of ours, compiled again at each Caddy release.

## Verification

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
