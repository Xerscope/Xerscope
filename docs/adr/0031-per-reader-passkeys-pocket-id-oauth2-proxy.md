# ADR-0031: Per-reader passkeys through Pocket ID and oauth2-proxy, replacing the shared basic_auth login

| | |
|---|---|
| Status | Proposed (implemented on its branch; Accepted when the maintainer merges it) |
| Date | 2026-11-30 |
| Scope | `deploy/compose.yaml`, `deploy/Caddyfile`, `deploy/Caddyfile.auth`, `deploy/pki.sh`, `deploy/.env.example`, `src/xerscope/app/sign_in.py`, `src/xerscope/app/views/sessions.py`, `src/xerscope/app/streamlit_app.py`, `src/xerscope/config.py`, `tests/test_docker.py`, `tests/test_sign_in.py`, `.github/workflows/tests.yml` (job `deploy`), `docs/deploy.md` §3, `SECURITY.md` |
| Sources | OWASP ASVS 5.0.0 V3.3, V6, V7, V10, V12, V16 (tag `v5.0.0`); NIST SP 800-63B-4 (AAL2 session limits, synced passkeys); Pocket ID v2.19.3 source and docs; oauth2-proxy v7.15.6 source and docs; Caddy 2.11.9 source (`forwardauth/caddyfile.go`) and docs (`forward_auth`, `request_header`, `log` query filter); Tailscale Funnel and Serve docs and source (`ipn/serve.go`, `cmd/tailscale/cli/serve_v2.go`); RFC 6265 §8.5; security advisories of each component read on 2026-11-30 |

Supersedes the authentication part of ADR-0025 once accepted; the rest of ADR-0025 (Funnel,
secret prefix, headers, redacted logs, locked app) stays in force.

**Replaced in part, 2026-12-24.** The visitor's TLS no longer ends in tailscaled, and the hop from tailscaled to Caddy
described here is gone: [ADR-0046](0046-the-visitors-tls-ends-in-caddy.md).

## Context

The remote stack (ADR-0025) authenticates every reader with one shared `basic_auth` login.
Against ASVS 5.0.0 Level 2 this leaves:

- no multi-factor authentication (6.3.3, L2: "L2 applications must force the use of MFA");
- a per-IP rate limit only, no per-account control (6.3.1); 300 requests a minute per IP
  is about 430 000 password guesses a day, and a client cycling IPv6 /64 prefixes resets it;
- one shared account (6.3.x; ANSSI hygiene guide: "les comptes d'accès doivent être
  nominatifs"): no reader revoked alone, none told apart in the log;
- no logout, no inactivity timeout, no absolute lifetime (7.3.1, 7.3.2, 7.4.1, 7.4.4):
  basic auth stays in the browser until it is closed;
- authentication events logged without identity (16.3.1).

Constraints: readers sit on corporate laptops and cannot install Tailscale; they have a
company account but the maintainer is outside that company's directory; **no SMTP**: the
stack has no mail relay and the app container no route to the internet; the NAS shares its
memory with other services.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Keep basic auth, tune the rate limit | none | no MFA, shared account: the gaps stay |
| Authelia forward-auth (TOTP, WebAuthn) | one container | enrolment and WebAuthn registration go through a notifier: SMTP, or a file the docs reserve "only for testing"; TOTP is relayable by a phishing site; cookie needs a `Domain` (no `__Host-`) |
| Company IdP (Entra ID) through oauth2-proxy | the company's IT registers an app and invites the maintainer as a guest | depends on that IT for every change; a multi-tenant app in the maintainer's own tenant needs admin consent anyway and cannot prove the reader did MFA |
| caddy-security (in-Caddy OIDC client) | no extra container | one maintainer; the ten findings of the 2023 Trail of Bits audit never formally closed (CVE-2024-21500: no limit on failed 2FA); logout does not end the IdP session |
| tinyauth | light | 2026 advisories include a TOTP bypass and cross-client code exchange; cookie not `Secure` by default |
| authentik, Keycloak | full IdP | heavy for a NAS (database, workers); large 2026 advisory list (authenticated RCE, SAML, SCIM) |
| Tailscale identity, tsidp | none | identity headers are "not available for Funnel traffic"; tsidp keeps `/authorize` tailnet-only |
| **Pocket ID (passkeys, OIDC) + oauth2-proxy behind Caddy `forward_auth`, Pocket ID on its own Funnel node (chosen)** | four containers, an internal CA, an app change | two fast-moving projects with a dense 2026 advisory history; Pocket ID's login page is public and outside the secret prefix |

## Decision

**Path of a request.**

```
xerscope.<tailnet>.ts.net/<prefix>/ ─▶ caddy (prefix, rate_limit, forward_auth) ─▶ oauth2-proxy ─▶ app
auth.<tailnet>.ts.net               ─▶ caddy-auth (rate_limit, route filter, headers, logs) ─▶ pocket-id
```

**Identity node.** Pocket ID refuses an `APP_URL` with a path (`"APP_URL must not contain a
path"`), and Funnel publishes only the node's own name (`"--service flag is not supported
with funnel"`). A second `tailscale` container (`auth`) with its own `caddy-auth` in its
namespace keeps every Caddy bound to 127.0.0.1. Sharing the app's host on another port or path
is refused: "Cookies do not provide isolation by port" (RFC 6265 §8.5). The node name is final:
passkeys are bound to it.

**Authentication.** Passkeys only, `WEBAUTHN_USER_VERIFICATION=required` (possession plus PIN or
biometric: a multi-factor cryptographic authenticator, AAL2 under NIST SP 800-63B-4, synced
passkeys included). Email login codes stay off (`EMAIL_ONE_TIME_ACCESS_*=false`, ASVS 6.3.6).
Sign-ups disabled; the admin creates each account.

**Enrolment and recovery without SMTP.** The admin calls the API with an API key:
`POST /api/users/<id>/one-time-access-token {"ttl": 1200}` (single use, 20 minutes; 12
characters whatever the duration in our build of Pocket ID, ADR-0048, docs/deploy.md §3; the UI's
shortest choice in v2 is one hour), after a call that confirms the reader's identity, and
sends the link out of band. The same procedure replaces a lost passkey (6.4.4). Each reader
registers two passkeys (laptop and phone). Admin break-glass: the CLI
`pocket-id one-time-access-token <user>` on the NAS.

**Authentication pathways (6.1.3, 6.3.4).** Exactly three: a passkey on the device; a passkey on
another device through the cross-device QR; the admin's one-time code. Nothing else.

**OIDC client (oauth2-proxy v7.15.6, distroless).** Confidential client, exact redirect URI,
`ALLOW_INSECURE_CALLBACK_URLS=false`. `code_challenge_method=S256`; `insecure_oidc_skip_nonce=false`
(its default is `true`); `--prompt=login` (Pocket ID then requires the passkey again,
`authorization_service.go:156`). `skip_oidc_discovery=true`: the issuer stays the public URL and
is checked, token and JWKS are fetched from Pocket ID's internal URL (`INTERNAL_APP_URL`), since
`internal` has no route out. `--trusted-proxy-ip` set to Caddy's address only (CVE-2026-76835:
with it unset "every client is therefore treated as a trusted proxy"; upstream issue 3506 still
open); Caddy overwrites `X-Forwarded-Uri` with `header_up X-Forwarded-Uri {uri}`. No
`skip_auth_routes`. Cookie `__Host-oauth2-proxy`, `Secure`, `HttpOnly`, `SameSite=Lax` stated
explicitly (3.3.1 to 3.3.4).

**Session limits.**

| Limit | Where | How |
|---|---|---|
| Absolute 8 h (7.3.2) | oauth2-proxy | `cookie_refresh=0`, `cookie_expire=8h`: without a refresh the signed timestamp keeps the login time (`stored_session.go:272` only resets it on refresh) |
| Refresh token (10.4.8) | Pocket ID | per-client refresh lifetime at its minimum (1 min); the client never refreshes. Residual: Pocket ID's refresh is sliding (fosite v1.4.3 `flow_refresh.go:118`). 2026-12-24: our build of Pocket ID accepts no refresh token (Gaps table) |
| Inactivity 30 min (7.3.1) | app | the time of the last rerun kept per sign-in (`iat`) in the app's memory; past 30 min every page of that sign-in shows only the way to sign in again, a tab reopened later included. An open page looks at its sign-in every minute, and a refusal that cannot end by itself (ended, idle, 8 h, restart, reader removed, expired token) stops its reading threads and drops its state, fragments and uploaded files (14.2.2), and so does a sign-in ahead of the clock, the safe side when the app's clock steps back. A restart of the app empties that memory, so every sign-in from before it is refused too; the start is the moment `xerscope app` launches the server (`XERSCOPE_STARTED`), not Streamlit's first import of `app/sign_in.py`, which follows the first sign-in |
| Logout (7.4.1, 7.4.4) | app + oauth2-proxy + Pocket ID | a "Sign out" link on every page: `/oauth2/sign_out?rd=/<prefix>/`. oauth2-proxy deletes the session it holds and its cookie, and calls Pocket ID's end-session with the ID token (`--backend-logout-url`), which revokes that sign-in's tokens (`end_session_service.go`, `RevokeSessionsByIDTokenHint`) and answers a redirect to its public `/logout` page; oauth2-proxy follows it, cannot resolve the public name inside the stack and logs `error while calling backend logout` after the revocation (seen on the NAS, 2026-12-02). Pocket ID's own browser session is over before that: caddy-auth expires its cookie on the answer that sends the reader back to the app (2026-12-24). The click also ends the sign-in in the app, for every tab: their WebSocket outlives the cookie |
| Revocation (7.4.2, 7.4.5) | oauth2-proxy + app | `authenticated_emails_file`, reloaded on change (`validator.go:30`) and checked on every request (`oauthproxy.go:1191`); the app checks the same file on each interaction, since the WebSocket outlives the HTTP check, and a removal it has seen ends that reader's earlier sign-ins for good, the line put back or not; the account is also disabled in Pocket ID |
| My sessions (7.4.3, 7.5.2) | app | oauth2-proxy passes the ID token (`pass_authorization_header`); the app lists the reader's sessions (device, sign-in time, token `iat`) and ends one or all others; a per-reader "not before" time refuses older tokens, listed or not, and each sign-in seen is ended by name, one ahead of the app's clock included (one never seen and ahead of it is not). The list leaves out sign-ins idle past the limit. A session is ended within 5 minutes of a sign-in only ("Ending another session asks for the passkey" below). Offered after a passkey change |
| Concurrent sessions (7.1.2), RP/IdP lifetimes (7.6.1) | documentation | one session per device, no cap; Pocket ID's own session `SESSION_DURATION=15` minutes |

**Pocket ID behind a secret entry.** It cannot sit under a prefix (its pages call `/api` and
`/_app` from the root), so `caddy-auth` answers 404 to any request that neither comes through
`/<XERSCOPE_AUTH_PATH>/...` nor carries the pass cookie that entry sets (`__Host-xerscope-pass`,
one day, Secure, HttpOnly, SameSite=Lax); the entry strips its prefix and goes on. oauth2-proxy's
`--login-url` goes through it; the admin uses it for `/setup`, `/settings` and the readers'
`/lc/<code>` links. A scanner that finds the name in the certificate logs never reaches Pocket
ID, whose unauthenticated routes carried most of its 2026 advisories. Obscurity on top of the
passkey, like the app's prefix, not a factor; the entry is masked in both Caddys' logs.

**Route filter on `caddy-auth`.** 404 on what the client never uses: the device flow
(`/api/oidc/device/*`, `/device`; it cannot be disabled in Pocket ID and carried the High
advisory of 2026-11-17), the sign-in from another device (`/api/device-login/*`), `/api/oidc/par`,
`/api/oidc/introspect`, `POST /authorize`.
`GET /authorize` without `code_challenge_method=S256` and a `code_challenge` answers 400, marked `X-Refused-By: pkce-s256` in the log. Caddy's `{http.request.uri.query.*}` and fosite's `Form.Get` both read the first value of the decoded query, so no request reads S256 at Caddy and `plain` at Pocket ID.

**PKCE `plain` (10.4.6).** Pocket ID accepts it globally (`EnablePKCEPlainChallengeMethod: true`,
`provider.go:54`). The Caddy filter compensates; it is not a fix. Upstream was asked to make it
an option and declined (pocket-id/pocket-id#1886, closed as not planned). Since 2026-12-24 the server itself refuses
it: see the Gaps table.

**Transport inside the stack (12.3.3, 12.3.4).** `deploy/pki.sh`, run on the host, creates an
internal CA, signs one certificate per service (397 days), gives each key to its container's
account (mode 600) and deletes the CA key; renewal is the same command, once a year. Every hop
uses TLS and each client trusts that CA only: Caddy to oauth2-proxy and to the app (Streamlit
`server.sslCertFile`), oauth2-proxy to Pocket ID (`--provider-ca-file`), `caddy-auth` to
Pocket ID. Services keep separate network namespaces; the app keeps no route to the internet.
Sharing one namespace over loopback was refused: the app would gain the `egress` route of the
Tailscale container, see every other service's port, and could take Caddy's port while Caddy
restarts. Since 2026-12-24 tailscaled to Caddy is TLS as well; tailscaled is the one client that
does not trust that CA only (Gaps table).

**Logs (16.3.1, 16.2.5, 16.4.x).** Pocket ID's audit log (sign-ins, 90 days) and Caddy's access
log with the reader's identity. Caddy deletes `code` and `state` from `request>uri` and the
Referer (`query { delete code delete state }`). Docker keeps the logs outside the containers;
shipping them to the NAS's log server and alerting on failure rates is a follow-up.

**Fixed addresses.** oauth2-proxy trusts only Caddy's address (`--trusted-proxy-ip`) and Pocket
ID only caddy-auth's (`TRUST_PROXY`), which sends it one address, the visitor's (15.3.4): the `internal` network has a fixed subnet and the two
Tailscale containers, whose namespaces the Caddys share, fixed addresses.

**Images.** `pocket-id:v2.19.3-distroless` (v3 is announced and breaking), `oauth2-proxy:v7.15.6`,
`tailscale:v1.106.6` and `caddy` 2.11.9, each pinned by digest in `deploy/<name>/Dockerfile`, its
binaries built there with Go 1.27.5 and x/net 0.64.0 (ADR-0028). All default to `:latest` for a first
start and are pinned by digest in `.env` (docs/deploy.md §7). All read-only, non-root, `cap_drop: [ALL]`, memory and PID caps.

**Two internal networks.** The app trusts the identity headers Caddy copies, unsigned. Only
Caddy (the app node's namespace) and oauth2-proxy share its network `internal`; Pocket ID and
the identity node sit on `identity`, with oauth2-proxy the one service on both. The parts that
face the internet without the app's prefix cannot call the app with forged headers.

**Secrets.** Three files under `secrets/` (Compose secrets, mode 600, owner 65532) and the keys of
`pki/`, on the NAS's disk; no vault (ASVS 13.3.1 asks for one from Level 2 where available): the
`docker` shared folder is readable by the admin only, and none of them is ever an environment
variable or a log line.

## Consequences

Positive:

- No password: credential stuffing and guessing have nothing to work on; passkeys cannot be
  relayed by a phishing page.
- One account per reader, revoked alone within one request; the log names the reader.
- No SMTP and no new route out of the stack.

Negative:

- Four more containers and an internal CA to keep current; two projects with many 2026
  advisories (Pocket ID: more than ten, two of them High since August; oauth2-proxy: critical ones in April and October): pins by
  digest, Dependabot, daily Trivy, their advisory feeds watched.
- The identity node's name is in the certificate logs; without its entry it answers 404 only.
  Pocket ID's admin pages sit behind the entry and the admin's passkey.
- Losing Pocket ID's database loses every passkey: an encrypted backup of its volume.
- Residuals written down: Pocket ID accepts PKCE `plain` (filtered at Caddy) and slides its
  refresh tokens (unused by the client). Both refused by our build since 2026-12-24 (Gaps table).

Open question for the maintainer: Pocket ID's admin pages behind the entry and the admin's passkey
(as implemented), or reachable from the tailnet only.

## Verification

- `tests/test_sign_in.py` (26 tests): the decision table of `sign_in.refusal` at each limit and one
  second past it (8 h, 30 min), the readers file, the ID token's `iat`, ending one sign-in among
  several, the gate in a headless run of the app (no sidebar and no data without a reader; the
  sign-out link with one; refused at the next rerun once removed from the readers file). Proven
  by 17 planted defects, all caught.
- `tests/test_docker.py`, the ADR-0031 block: oauth2-proxy's flags and the ones that must be
  absent; the two trusted addresses inside the fixed subnet; Pocket ID's settings; caddy-auth's
  order (rate limit, 404, 405, PKCE 400, proxy); TLS on every hop with the internal CA only and
  each key mounted by its own service; `pki.sh` run for real (each certificate verified by the
  CA, keys 600, owners); `code` and `state` masked in both logs. The earlier tests of the stack
  updated from basic auth to the sign-in (counts of services, the `route` block, the scans).
- CI job `deploy`, the stack under Docker (its first run found the cookie secret written as base64:
  oauth2-proxy reads 16, 24 or 32 raw bytes, now `openssl rand 32`): both nodes' tailscaled on a read-only root; the two
  identity images run as non-root; Caddy sends a visitor without a session to oauth2-proxy over
  TLS (302 to its start page), and oauth2-proxy to Pocket ID with `code_challenge_method=S256`,
  `prompt=login`, a nonce and the exact callback; a forged `X-Forwarded-Uri` changes nothing; the
  callback's code and state appear in no log; caddy-auth answers 404 to the root, the API, the
  sign-in, the setup and an authorization request without the entry or with a wrong pass, 200 with
  the pass, and reaches Pocket ID over TLS (discovery with the public issuer); it answers 404 on the five closed routes, 405 on a POST, 400 on the four
  requests without PKCE S256 and lets the S256 one through; headers on 404 and 302; both rate
  limits (429); Trivy on the oauth2-proxy and Pocket ID images.
- `.github/workflows/signed-in.yml` (`scripts/signed_in.py`): the whole stack behind a TLS edge in
  Tailscale's place, and a browser with a virtual WebAuthn authenticator. It enrols readers by login
  code, signs in, is refused at the callback when the reader is not listed, tries the WebSocket from
  seven origins, reads every cookie, signs out and replays the cookies, reads the logs, then stops
  oauth2-proxy and gets 502. On a pull request that touches the stack or the app, and weekly; it gates
  no publish (ADR-0027).
- Since 2026-12-24 `signed_in.py` also asks oauth2-proxy's pages with a reader's cookies, the encoded addresses
  included (404, no header naming the reader); after Sign out and after a typed `/oauth2/sign_out`, sends the copy to
  sign in; restarts the session store (no session comes back, not even once the reader signs in again); stops it
  (nobody gets in); checks that Pocket ID keeps no session cookie and that its account page asks to sign in,
  signs in a second time after Sign out, and reads the refused reader's page: no policy error, no version
  (`--footer=-`, 13.4.6; the hash of its one script is in the policy and checked by oauth2-proxy's build).
- `signed_in.py` last restarts `sessions` and `oauth2-proxy` with `--cookie-expire=1m` in a copy of
  `compose.yaml` and checks that a session asked every 10 s is sent to sign in after it; the figure 8 h itself
  is held by `tests/test_docker.py`.
- Not run by CI: the removed reader at oauth2-proxy, tailscaled signed in.
  Those rest on the source lines below and on the app's own tests.

## Evidence for the behaviours this record relies on

Read in the pinned releases' source on 2026-11-30.

| Claim | Source (tag, file:line) |
|---|---|
| oauth2-proxy keeps the sign-in time unless it refreshes | oauth2-proxy v7.15.6 `pkg/middleware/stored_session.go:272-274` (`CreatedAtNow()` on refresh only); `pkg/cookies/cookies.go:49` (MaxAge = cookie_expire) |
| the readers file is reread on change and checked on every request | oauth2-proxy v7.15.6 `validator.go:30` (`WatchFileForUpdates`), `oauthproxy.go:1191` (`invalidEmail` in `getAuthenticatedSession`) |
| Pocket ID refuses an APP_URL with a path | pocket-id v2.19.3 `backend/internal/common/env_config.go:398` |
| Pocket ID accepts PKCE plain | pocket-id v2.19.3 `backend/internal/oidc/provider.go:54` |
| fosite reads the PKCE method as the first value of the decoded form | pocket-id/fosite v1.4.3 `handler/pkce/handler.go:43`, `authorize_request_handler.go:483` |
| Pocket ID's refresh token slides | pocket-id/fosite v1.4.3 `handler/oauth2/flow_refresh.go:118` |
| every client gets the device grant | pocket-id v2.19.3 `backend/internal/oidc/client.go:54` |
| a login code is single use; the API takes any duration over 1 s | pocket-id v2.19.3 `internal/onetimeaccess/actor.go:125`, `internal/dto/validations.go:57` |
| a disabled user cannot refresh | pocket-id v2.19.3 `internal/oidc/claims_service.go:79` |
| `prompt=login` forces the passkey again | pocket-id v2.19.3 `internal/oidc/authorization_service.go:156` |
| a login code has 6 characters for a TTL of 15 min or less, 12 above; the CLI's lasts one hour | pocket-id v2.19.3 `backend/internal/onetimeaccess/service.go` (`generateToken`), `backend/internal/cmds/one_time_access_token.go` |
| with sign-in by email off, the code page submits 12 characters only | pocket-id v2.19.3 `frontend/src/routes/login/alternative/code/+page.svelte` (`codeComplete`, `longCodeRequested`) |
| the code exchange is limited to 1 try per 10 s per address, burst 5 | pocket-id v2.19.3 `backend/internal/middleware/rate_limit.go`, `backend/internal/onetimeaccess/module.go` |
| end-session revokes the tokens of the hinted sign-in, then redirects to `/logout` without a logout callback URL | pocket-id v2.19.3 `backend/internal/oidc/end_session_handler.go`, `end_session_service.go`, `store.go` (`RevokeSessionsByIDTokenHint`) |
| `REQUIRE_USER_EMAIL` defaults to true and is checked on create and update | pocket-id v2.19.3 `backend/internal/appconfig/model.go`, `backend/internal/service/user_service.go` |
| Streamlit accepts a WebSocket only when its Origin names the Host | streamlit `web/server/starlette/starlette_websocket.py` (`_is_origin_allowed`) |
| `ENCRYPTION_KEY_FILE` is read from a file | pocket-id v2.19.3 `internal/common/env_config.go:570` |
| forward_auth deletes a client's copy of a copied header, sets its own X-Forwarded-Uri | caddy v2.11.9 `modules/caddyhttp/reverseproxy/forwardauth/caddyfile.go:216`, `:94` |
| `tls_trust_pool file <pem>` and `multi_regexp` exist in that syntax | caddy v2.11.9 `modules/caddytls/capools.go:185`, `modules/logging/filters.go:871` |

## The app verifies the ID token (2026-12-24)

Until then the app read the reader from `X-Auth-Request-Email` and the sign-in from a token it did not verify: whoever could
open a connection to `app:8501` could be any reader. Three ways out were compared:

| Option | Cost | Limit |
|---|---|---|
| **Verify the token in the app (chosen)** | PyJWT and cryptography in the image; one service that runs once at each start | a holder of a genuine token (Caddy, oauth2-proxy) can still use it until its 8 h end |
| Keep trusting the network | none | four Level 1 and 2 requirements stay open (9.1.1, 9.1.2, 9.1.3, 9.2.3) |
| Headers only, from oauth2-proxy's alpha configuration | every flag moved to a new file format | the headers stay unsigned |

- `app/id_token.py` accepts RS256 only, a key by its name from the file only, the issuer and client of this stack only.
- The app has no route to Pocket ID and gets none. `issuer-keys` (`deploy/issuer_keys.py`) has one, on the `identity` network: it copies
  the public keys to a volume the app mounts read-only. After `pocket-id key-rotate`, recreate the stack: every reader signs in again.
- `amr` is not checked. Pocket ID v2.19.3 writes there how its own session was opened, `otp` for 15 minutes after the login code of an
  enrolment, even when the passkey was asked since (`oidc/authorization_handler.go:75`): each new reader would be refused.
- The reader is still the email (10.5.2), now from the verified token. Since 2026-12-24 it is the `sub` (gaps table, 10.5.2).
- `exp`, one hour at Pocket ID, is checked at each opening of the page's WebSocket. The page then lives by the session's limits, 30
  minutes idle and 8 hours. After that hour, a new tab, a reload or a connection cut and made again asks for the passkey, and signing in
  again ends the other tabs. Checking it once for each sign-in would have spared the reader this, and accepted an expired token for up to 7
  hours. The app tells one opening from another by `Sec-WebSocket-Key`, new at each handshake.

## oauth2-proxy and a copied cookie (2026-12-24)

With the session in the cookie, nothing at oauth2-proxy can end a copy (7.4.1). A first choice kept the cookie store and
had Caddy answer 404 on oauth2-proxy's other pages. It did not close them: Caddy's `path` matcher decodes and cleans
the address, oauth2-proxy routes on the encoded one (v7.15.6 `oauthproxy.go`, `UseEncodedPath`), so
`/oauth2/static%2Fx` reached its catch-all and came back with the ID token, to a copy, after Sign out. The maintainer
asked for the choice that closes.

| Option | Cost | Limit |
|---|---|---|
| Cookie sessions, Caddy refusing the other pages | none | oauth2-proxy still honours a copy after sign-out; one reading of the address away from giving it |
| **Sessions held by the server, in Valkey (chosen)** | one more service and image, a password, a certificate; everyone signs in again at its restart | a session nobody signs out lives its 8 hours |
| The same store on a volume | a restart keeps the readers signed in | session data on a disk; a snapshot could bring an ended session back |

- **The new service** (`sessions` in `compose.yaml`): oauth2-proxy's `--session-store-type=redis`. The cookie is now a
  ticket, the key of the session and the key that decrypts it (`pkg/sessions/persistence/ticket.go`). Sign-out deletes
  the session, with the app's button or by the address: every copy of the cookie is refused.
- **Valkey and not Redis**: the same protocol, under the BSD licence, maintained under the Linux Foundation. The
  project's own image, 9.2.2 (2026-12-09, security fixes), pinned by digest, scanned in CI with no exception and every
  day; nothing of it is compiled by us. Dependabot proposes each new one.
- **Closed to all but oauth2-proxy**: a network of its own with no way out; TLS 1.3 only, with a certificate of
  `pki.sh`; no plain port; one account, whose SHA-256 is all the store holds, limited to `get`, `set`, `del` and `ping`
  on oauth2-proxy's keys (`deploy/sessions.sh`). No client certificate: oauth2-proxy v7.15.6 sends none
  (`pkg/sessions/redis/redis_store.go`).
- **In memory only** (no snapshot, no append file): a restart ends every session and nothing brings one back. A page
  already open never asks the store again: signing everybody out restarts the app too
  (`docker compose restart sessions xerscope`). With the store down, nobody gets in.
- **A new session at each sign-in**: oauth2-proxy saves under the ticket of the cookie that comes with the callback
  (`persistence/manager.go`, `Save`), which after a restart of the store would give a copy of that cookie the reader's
  new session. Caddy drops the session cookie from the callback.
- **The pages**, as well: Caddy passes on `start`, `callback`, `sign_in`, `sign_out` and the three static files, matched
  on the address as sent, answers 404 on every other address under `oauth2/`, and deletes `Authorization`,
  `X-Auth-Request-*` and `Gap-Auth` from whatever oauth2-proxy answers a visitor.

What stays, by the nature of a session cookie and of an open connection: a copy of a session nobody signs out reads the
app until the app finds it idle 30 minutes, and for 8 hours at most (a copy the app never saw has no idle limit); a
sign-out made by typing the address does not reach a page already open, which the app ends at its idle or 8 hour limit;
a session ended from "My sessions" stays in the store, and the app refuses it.

**The prefix in oauth2-proxy's log** (16.2.5). oauth2-proxy logs in clear a redirect it refuses (v7.15.6
`pkg/app/redirect/validator.go`), and took the address asked for one. Caddy now gives its pages `X-Forwarded-Uri: /`,
which sends the reader to the same place (`getters.go`: an address under its own prefix already gave `/`), and gives
`rd` the path asked only when it is a plain one, as every page of the app: names that start with a letter, a digit or
`_`, one `/` between them. Any other (`//`, `/./`, `/../`) leads to the app's root. What stays: whoever writes the prefix
into an `rd` or an `X-Auth-Request-Redirect` of their own that is refused puts it in that log; they hold the prefix
already.

## Pocket ID's session ends at the redirect (2026-12-24)

`__Host-access_token` is a self-contained token of 15 minutes; Pocket ID's sign-out only empties the cookie, and
signing out of the app does not reach it: on a shared computer the next person could open the account page and add a
passkey.

| Option | Cost | Limit |
|---|---|---|
| Wait for Pocket ID v3 | none | open until then |
| Send the sign-out through Pocket ID's end-session | one more redirect, and caddy-auth's filter opened for it | runs only when the reader signs out |
| **caddy-auth empties the cookie when Pocket ID sends the reader to the app (chosen)** | four lines; `XERSCOPE_HOST` passed to caddy-auth | a copy of the cookie lives its 15 minutes |

An enrolment is unchanged: its session starts at `/lc/<code>` and the passkey is added before the app is opened. An
administrator who has just opened the app gives the passkey again for Pocket ID's admin pages.

## Ending another session asks for the passkey (7.5.2)

"My sessions" ends another session, one or all, only within 5 minutes of this browser's sign-in (the ID token's
`iat`; the app accepts a sign-in only when the passkey was asked for, 6.8.4). Later it offers to sign in again.
The server checks it at the click.

What the provider in place does not allow: oauth2-proxy v7.15.6 has no way to ask for the passkey within a
session. Asking again is signing out and in, so this browser's session ends first and its page starts over. It is
a window after a sign-in, not a passkey for each click.

Adding or removing a passkey is done on Pocket ID's account page, outside the app. Pocket ID v2.19.3 asks for an
open session there and for no new passkey (`backend/internal/webauthn/module.go`); its session lasts 15 minutes.

## Gaps after this record (ASVS 5.0.0, Level 2)

| Requirement | State |
|---|---|
| 6.3.1, 6.3.3, 6.3.4, 6.3.6, 6.4.1, 6.4.4 | closed: rate limits (caddy-auth 300 a minute, Pocket ID 1 code try per 10 s per address), passkeys with user verification, three documented pathways, no email factor, a single-use code of 12 characters valid 20 minutes (caddy-auth refuses any other length; the release makes 6 for 15 minutes or less, our build 12: ADR-0048), identity checked by call |
| 7.3.1, 7.3.2, 7.4.1 to 7.4.5, 7.5.2, 7.1.x, 7.6.1 | closed in the app and oauth2-proxy (the table above); documented here. 2026-12-24: the app checks every HTTP request with the page's rule (`app/sign_in.py` `ReaderOnly`), and oauth2-proxy keeps the sessions on the server, so sign-out ends every copy of the cookie ("oauth2-proxy and a copied cookie" above). Residual: idle, removal from My sessions and a restart of the app end the session in the app only; the health check and `/_stcore/host-config` (server options, asked before a reconnection) stay open, and a request is not an action; a session nobody signs out lives 8 h, idle limit 30 minutes once the app has seen it; a sign-out by the typed address leaves a page already open to the app's limits |
| 3.3.1 to 3.3.4 | closed: `__Host-xerscope`, Secure, HttpOnly, SameSite=Lax. Three cookies stay apart, by the product that sets them: `_streamlit_xsrf` (Streamlit; read by its page, that is its purpose), `__Secure-reauthentication_token` (Pocket ID; no `__Host-` name) and `locale` (Pocket ID; the language, written by its page without Secure). The signed-in workflow fails on any other |
| 10.2.1, 10.4.1, 10.4.10, 10.5.1, 10.5.3, 10.5.4 | closed: PKCE S256, exact callback, confidential client, nonce, issuer, audience |
| 10.5.2 (the user by `sub`) | closed (2026-12-24): oauth2-proxy takes `sub` for its session's identity (`--oidc-email-claim=sub`, v7.15.6 `providers/provider_data.go`), the readers file lists one `sub` per line and the app keys on the token's `sub`; the email is a label on "My sessions". Pocket ID's `sub` is the account's UUID (v2.19.3 `oidc/claims_service.go`, `model/base.go`). oauth2-proxy no longer reads `email_verified` (it does for the `email` claim only), which decides nothing now. `X-Auth-Request-Email` and the logs carry the `sub`. Tested against the app and read in oauth2-proxy's source; the whole stack with these flags runs in the signed-in workflow only |
| 12.3.3, 12.3.4 | 2026-12-24: 12.3.3 closed, tailscaled to Caddy is TLS too. 12.3.4 closed between the containers, open on that hop: tailscaled adds the internal CA to its public roots (`SSL_CERT_DIR`), which its ACME renewals need (docs/security.md). Serve does check an internal CA; this record said it could not |
| 16.2.5 | closed: code, state, challenge, nonce, prefix and entry masked in both Caddys' logs, and on the identity node the admin's API key (`X-Api-Key`) and a reader's one-time code (`/lc/<code>`, `/api/one-time-access-token/<code>`); oauth2-proxy's request log off (`--request-logging=false`: its default prints the URI); Pocket ID at `LOG_LEVEL=warn` (no request lines); the CI job greps every container's log for them |
| 16.3.1 to 16.3.3, 16.4.1 | closed: sign-ins in Pocket ID's audit log; the app logs each sign-in first seen, each refusal with its reason and each session ended (sub with repr, never a token; 2026-12-24: the log named the email before) |
| 10.4.6 (PKCE plain at the server), 10.4.8 (absolute refresh) | closed in our build of Pocket ID (2026-12-24, `deploy/pocket-id/Dockerfile`, a checked patch of `internal/oidc/provider.go`; the build fails when a line to change moved): `EnforcePKCE` on and `plain` off, so an authorization request without a challenge or with any method but S256 is refused whatever the client's PKCE box says; the two refresh-grant handlers left out, so no refresh token is accepted (one is still issued with each code and buys nothing; no client here refreshes). caddy-auth keeps its S256 filter and answers 404 on `/api/oidc/token`. Proven on the server itself (`scripts/idp_refusals.py`, CI job `deploy`). What remains: Pocket ID refuses after the sign-in and consent, not before them; its discovery document still announces `plain` and `refresh_token`; the patch is read again at each new Pocket ID release. A host has it once it pulls an image built with it |
| 2.1.3, 6.1.1, 8.1.1, 8.1.2, 11.1.1, 11.1.2, 13.1.1, 14.1.1, 14.1.2, 15.1.1, 15.1.3, 16.1.1 | closed: docs/security.md (roles, data levels, keys, logs, limits, connections) and the time to fix a flaw in SECURITY.md |
| 16.4.3 (logs sent to a separate system) | closed once the logs machine runs: a second machine, RELP over TLS, a mail on repeated failed sign-ins (ADR-0045, docs/deploy.md §12) |
| 7.4.1 (Pocket ID's own session) | closed for the browser (2026-12-24): its cookie is expired on the answer of `/authorize` that sends the reader to the app, so the session only serves the sign-in in progress ("Pocket ID's session ends at the redirect" above). Still open: a copy of the cookie taken during those seconds or before is good until its 15 minutes are over (Pocket ID keeps no list of them), and a session opened on Pocket ID without going to the app lives its 15 minutes |
| End-to-end sign-in in CI | closed: the signed-in workflow (Verification) |
| 9.1.1, 9.1.2, 9.1.3, 9.2.2, 9.2.3, 4.1.3, 6.8.2 (the app) | closed: "The app verifies the ID token" below |
| 6.8.4 (how the reader was authenticated) | closed: the app refuses a sign-in whose passkey was not asked for (`auth_time` against `rat`) |
| 9.2.1 (the token's own expiry) | closed: an expired token (one hour) opens no page. The page a valid token opened lives by the session's limits (7.3.1, 7.3.2) |
| 13.3.1 (a secrets vault) | accepted: `secrets/` and the keys of `pki/` are files of mode 600, each owned by the account that reads it, in the project folder of the host (mode 700, docs/deploy.md §4), never in the environment or a log |

## References

- ADR-0025 (remote stack), ADR-0024 (local defaults), ADR-0026 to ADR-0028 (supply chain).
- `docs/backlog.md`, "Deployment and CI": shared login, argon2id (both closed by this record).
- Pocket ID: `backend/internal/common/env_config.go` (APP_URL), `internal/oidc/provider.go`,
  `internal/oidc/store.go`, `internal/oidc/claims_service.go`, `internal/onetimeaccess/`,
  `internal/middleware/rate_limit.go` (tag v2.19.3); issue 224, discussion 302.
- oauth2-proxy: `pkg/middleware/stored_session.go`, `validator.go`, `oauthproxy.go`,
  `providers/providers.go` (tag v7.15.6); issue 3506.
