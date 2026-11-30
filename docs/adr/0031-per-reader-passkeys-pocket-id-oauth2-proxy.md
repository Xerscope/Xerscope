# ADR-0031: Per-reader passkeys through Pocket ID and oauth2-proxy, replacing the shared basic_auth login

| | |
|---|---|
| Status | Proposed |
| Date | 2026-11-30 (proposal, not yet coded) |
| Scope | `deploy/compose.yaml`, `deploy/Caddyfile`, a second Caddyfile and `serve.json` for the identity node, `deploy/.env.example`, `src/xerscope/app` (logout link, idle and absolute limits, revocation, "My sessions" page), `tests/test_docker.py`, `.github/workflows/tests.yml` (job `deploy`), `docs/deploy.md`, `SECURITY.md` |
| Sources | OWASP ASVS 5.0.0 V3.3, V6, V7, V10, V12, V16 (tag `v5.0.0`); NIST SP 800-63B-4 (AAL2 session limits, synced passkeys); Pocket ID v2.19.3 source and docs; oauth2-proxy v7.15.6 source and docs; Caddy 2.11.9 source (`forwardauth/caddyfile.go`) and docs (`forward_auth`, `request_header`, `log` query filter); Tailscale Funnel and Serve docs and source (`ipn/serve.go`, `cmd/tailscale/cli/serve_v2.go`); RFC 6265 §8.5; security advisories of each component read on 2026-11-30 |

Supersedes the authentication part of ADR-0025 once accepted; the rest of ADR-0025 (Funnel,
secret prefix, headers, redacted logs, locked app) stays in force.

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
`POST /api/users/<id>/one-time-access-token {"ttl": 600}` (single use, 10 minutes; the UI's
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
| Refresh token (10.4.8) | Pocket ID | per-client refresh lifetime at its minimum (1 min); the client never refreshes. Residual: Pocket ID's refresh is sliding (`flow_refresh.go:128`), reported upstream |
| Inactivity 30 min (7.3.1) | app | last activity kept per reader on the server side; past 30 min, the Streamlit session is purged and the browser sent to logout, including a tab reopened later |
| Logout (7.4.1, 7.4.4) | app + oauth2-proxy + Pocket ID | a "Sign out" link on every page: `/oauth2/sign_out?rd=<Pocket ID end-session>` |
| Revocation (7.4.2, 7.4.5) | oauth2-proxy + app | `authenticated_emails_file`, reloaded on change (`validator.go:30`) and checked on every request (`oauthproxy.go:1191`); the app checks the same file on each interaction, since the WebSocket outlives the HTTP check; the account is also disabled in Pocket ID |
| My sessions (7.4.3, 7.5.2) | app | oauth2-proxy passes the ID token (`pass_authorization_header`); the app lists the reader's sessions (device, sign-in time, token `iat`) and ends one or all others; a per-reader "not before" time refuses older tokens. Offered after a passkey change |
| Concurrent sessions (7.1.2), RP/IdP lifetimes (7.6.1) | documentation | one session per device, no cap; Pocket ID's own session `SESSION_DURATION=15` minutes |

**Route filter on `caddy-auth`.** 404 on what the client never uses: the device flow
(`/api/oidc/device/*`, `/device`; it cannot be disabled in Pocket ID and carried the High
advisory of 2026-11-17), `/api/oidc/par`, `/api/oidc/introspect`, `POST /authorize`.
`GET /authorize` without exactly one `code_challenge_method=S256` answers 400.

**PKCE `plain` (10.4.6).** Pocket ID accepts it globally (`EnablePKCEPlainChallengeMethod: true`,
`provider.go:54`). The Caddy filter compensates; it is not a fix. A change is proposed upstream
to make it an option.

**Transport inside the stack (12.3.3, 12.3.4).** An init container creates an internal CA and
one certificate per service into a volume (one-year validity, renewal documented). Every hop
uses TLS and each client trusts that CA only: Caddy to oauth2-proxy and to the app (Streamlit
`server.sslCertFile`), oauth2-proxy to Pocket ID (`--provider-ca-file`), `caddy-auth` to
Pocket ID. Services keep separate network namespaces; the app keeps no route to the internet.
Sharing one namespace over loopback was refused: the app would gain the `egress` route of the
Tailscale container, see every other service's port, and could take Caddy's port while Caddy
restarts.

**Logs (16.3.1, 16.2.5, 16.4.x).** Pocket ID's audit log (sign-ins, 90 days) and Caddy's access
log with the reader's identity. Caddy deletes `code` and `state` from `request>uri` and the
Referer (`query { delete code delete state }`). Docker keeps the logs outside the containers;
shipping them to the NAS's log server and alerting on failure rates is a follow-up.

**Images.** `pocket-id:v2.19.3-distroless` (no advisory affects it; v3 is announced and
breaking), `oauth2-proxy:v7.15.6`, `caddy` 2.11.9 built with Go 1.27.4 and x/net 0.63.0
(already enforced by `deploy/caddy/Dockerfile`), `tailscale:v1.104.7`. All by digest, all
read-only, non-root, `cap_drop: [ALL]`, memory and PID caps.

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
- Pocket ID's login page, and its admin pages behind the admin's passkey, are public at
  `auth.<tailnet>.ts.net`, found through certificate logs.
- Losing Pocket ID's database loses every passkey: an encrypted backup of its volume.
- Residuals written down: Pocket ID accepts PKCE `plain` (filtered at Caddy) and slides its
  refresh tokens (unused by the client).

Open question for the maintainer: Pocket ID's admin pages public behind the admin passkey, or
reachable from the tailnet only.

## Verification

- `tests/test_docker.py`, extended: no `basic_auth`; `forward_auth` before `reverse_proxy` and
  after `rate_limit`; `header_up X-Forwarded-Uri {uri}`; every Caddy bound to 127.0.0.1; the
  route filter of `caddy-auth`; `code` and `state` deleted from the logs; every new service
  read-only, non-root, no capability, capped, no published port, secrets as files; oauth2-proxy
  flags (`trusted-proxy-ip`, `code-challenge-method=S256`, nonce, `cookie-refresh=0`,
  `cookie-expire=8h`, `__Host-` name); TLS on every internal hop.
- CI job `deploy`, end to end with a virtual authenticator (Playwright, WebAuthn): sign-in;
  401 without a session; a forged `X-Auth-Request-User` or `X-Forwarded-Uri` does not pass;
  `plain` and duplicated `code_challenge_method` answer 400; device-flow routes 404; a removed
  email is refused on the next request and its open session ends; logout then sign-in asks for
  the passkey; a cookie older than 8 h is refused.
- `tests/test_app.py`: the sign-out link on every page; the idle limit on a simulated clock;
  "My sessions" ends one session and refuses an older token.

## References

- ADR-0025 (remote stack), ADR-0024 (local defaults), ADR-0026 to ADR-0028 (supply chain).
- `docs/backlog.md`, "Deployment and CI": shared login, argon2id (both closed by this record).
- Pocket ID: `backend/internal/common/env_config.go` (APP_URL), `internal/oidc/provider.go`,
  `internal/oidc/store.go`, `internal/oidc/claims_service.go`, `internal/onetimeaccess/`,
  `internal/middleware/rate_limit.go` (tag v2.19.3); issue 224, discussion 302.
- oauth2-proxy: `pkg/middleware/stored_session.go`, `validator.go`, `oauthproxy.go`,
  `providers/providers.go` (tag v7.15.6); issue 3506.
