# Security reference: who, what data, which keys, which logs, which limits

For the person who runs or reviews the remote stack (`deploy/`). How to install it is in [deploy.md](deploy.md), why it is built
this way in [ADR-0031](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md), how to report a flaw in
[SECURITY.md](../SECURITY.md). The numbers below are read against the files that set them by
`tests/test_security_reference.py`. The requirement numbers are OWASP ASVS 5.0.0's.

## Who may do what (8.1.1, 8.1.2)

There are no roles inside the app: every reader sees every export of the folder.

| Who | May | Set by |
|---|---|---|
| A visitor without a passkey sign-in | see the sign-in page; everything else answers 404 or goes to it | Caddy, oauth2-proxy |
| A reader (their `sub` in `readers/emails.txt`, a passkey in Pocket ID) | read every export, compute, download; upload a standard, report counts, a report layout and a Dalux export for their own session; list their own sign-ins and, within 5 minutes of signing in, end them | oauth2-proxy and the app, both on the readers file |
| The administrator (the host's account, Pocket ID's admin) | add and remove readers, put exports, read the logs, change the stack | the host's file permissions, Pocket ID |

- A reader cannot choose a folder, upload an `.xer`, see another reader's session, or change their own email.
- Downloads are anonymised by default. Any reader may switch that off: they already read the names on the pages.
- To give two groups different schedules, run two stacks with two exports folders.

## What the data is (14.1.1, 14.1.2)

| Level | Data | Where it is | Rule |
|---|---|---|---|
| Secret | the keys and tokens of the next table | `deploy/.env`, `secrets/`, `pki/*.key`, `caddy-data/`, `pocket-id-data/` | never in a log, an image, the repository or an environment variable (but the Tailscale key, for the first start) |
| Confidential | the exports, and the words taken from them (`lexicon/`) | the exports folder, the app's memory, the reader's downloads | read-only for the app, never written by it, `no-store` in the browser; kept as long as the administrator keeps the files |
| Personal | the readers' emails and account identifiers (`sub`), IP addresses, browser names, sign-in times | `readers/emails.txt`, Pocket ID, the logs, the app's memory | the administrator alone; a reader sees their own; deleted with the account, and with the logs |
| Public | the code, the images, the documents | GitHub, the registry | no real schedule, ever (ADR-0014) |

## Keys and secrets (11.1.1, 11.1.2, 13.3.4)

| Key | Protects | Kind | Renewed | If it leaks |
|---|---|---|---|---|
| Readers' passkeys | the sign-in | a key pair per device; Pocket ID holds the public half | when a device changes | delete the passkey in Pocket ID, end the sessions, enrol again |
| Pocket ID's signing key | the ID tokens; the app checks them with the public half, in the `issuer-keys` volume | RSA 2048, SHA-256; made and held by Pocket ID | on a leak | `pocket-id key-rotate`, then recreate the stack: `issuer-keys` copies the new key, everybody signs in again |
| `secrets/idp_encryption_key` | Pocket ID's private keys at rest | 32 random bytes | on a leak | re-encrypt with Pocket ID's command, keep the old key until it worked |
| `secrets/oidc_client_secret` | oauth2-proxy to Pocket ID | made by Pocket ID | once a year, and on a leak | a new secret in the client's page, the file, recreate the stack |
| `secrets/cookie_secret` | the signature of the session cookie, a ticket to a session of the store | 32 random bytes | on a leak | a new file, recreate the stack: everybody signs in again |
| `secrets/sessions_client` | oauth2-proxy to the session store: the password | 32 random bytes (`deploy/sessions.sh`) | on a leak | `sh sessions.sh`, recreate the stack: everybody signs in again |
| `secrets/sessions_acl` | the store's one account: the SHA-256 of that password and what it may do | made with it | with it | as above |
| `pki/*.key` | TLS between the containers | ECDSA P-256, SHA-256, 397 days; the CA key is deleted once it has signed | once a year | `sh pki.sh <app-uid>`, recreate the stack |
| `TS_AUTHKEY` | joining the tailnet | single use | not reused | revoke it in Tailscale's console |
| The certificate key of each public name (`caddy-data/`, one folder per node) | the readers' TLS, which ends in that node's Caddy | ECDSA P-384 (P-256 until the first renewal of a certificate obtained before 2026-12-24), a Let's Encrypt certificate | by Caddy, before it expires | first revoke the certificate, which needs its key or the ACME account: no tool of the stack does it (Caddy has no revoke command). With certbot, as root, in `caddy-data/<node>/caddy/certificates/<authority>/<name>/`: `certbot revoke --cert-path <name>.crt --key-path <name>.key --reason keyCompromise --no-delete-after-revoke` ([Let's Encrypt, revoking](https://letsencrypt.org/docs/revoking/)). Only then delete `caddy-data/<node>/caddy/certificates` and recreate the stack: a new key, one of the 5 certificates a week |
| The ACME account key (in the same folders) | ordering those certificates | made by Caddy at the first order | on a leak | first deactivate the account at the CA, with that key ([RFC 8555, 7.3.6](https://www.rfc-editor.org/rfc/rfc8555#section-7.3.6); no tool of the stack does it): until then whoever holds a copy can use the account, so keep yours. Only then delete `caddy-data/<node>/caddy/acme` and recreate the stack: a new account |
| The node keys (Tailscale volumes) | the public names: whoever holds one takes the name, then can have a certificate issued for it | made by tailscaled | never: the key of a tagged node does not expire by default ([Tailscale, key expiry](https://tailscale.com/docs/features/access-control/key-expiry)), and is left so, since an expired key would take the site down | delete the machine in the console, start with a new key |

The two URL prefixes (`XERSCOPE_PATH`, `XERSCOPE_AUTH_PATH`) keep scanners away. They are masked in the logs, but they are not a
factor: nothing opens with a prefix alone. The app's code uses SHA-256 to recognise a file by its content and, with a random
key (HMAC), to make the anonymised names; it checks the ID token's signature (RS256) with PyJWT and cryptography.

## What is logged (16.1.1, 16.2.3)

| Component | Events | Holds | Never holds |
|---|---|---|---|
| Caddy, both | each request: time, path, status, visitor's address; the refusals (403, 404, 429); each certificate order, issue and failure | address, browser | prefixes, codes, tokens, cookies, download names |
| Pocket ID, audit log (90 days) | each successful sign-in, each passkey added or removed | email, address, browser | keys |
| The app | a sign-in first seen, a refusal and its reason, sessions ended and how; wrong lines of the readers file by number; errors with their traceback | `sub`, sign-in time | tokens, schedule content on purpose |
| oauth2-proxy | each sign-in, accepted or refused; its own errors | `sub`, Pocket ID user name, address | requests (`--request-logging=false`), tokens |
| The session store (Valkey) | its start and its errors | none of a reader's | sessions, the password |
| tailscaled | its own errors, a visitor's address among them when its Caddy does not answer | address | requests, what a visitor sends or reads |

A failed passkey is a 400 on `/api/webauthn/login/finish` in caddy-auth's log: Pocket ID's audit log holds the successes only. The
containers write to the journal of their machine, which, once deploy.md §12 is done, sends every line to a second one, over TLS, within seconds: that one keeps
them 90 days, the app's machine can neither read nor change them there, and five failed sign-ins send a mail that names nobody
(16.4.2, 16.4.3; ADR-0045, [deploy.md](deploy.md) §12). The daily certificate check mails on a problem and when it could not
look, and the third day without its "ok" sends a mail too (ADR-0046).

## Limits (2.1.3, 6.1.1, 15.1.3)

| Limit | Value | Past it |
|---|---|---|
| Requests per visitor | 300 a minute, on each node | 429 |
| Uploads per visitor | 30 in 10 minutes | 429 |
| A connection to a public name | 10 s to finish the TLS handshake and to send the headers, 16 kB of headers, 1 minute idle | closed (431 for the headers) |
| An upload | 1 MB | refused |
| A standard | 64 checks; 200 characters a name, 4000 a description; one uploaded at a time | refused, with the reason |
| A report count | a whole number of zero or more | refused, naming the check |
| Failed passkeys, per visitor | 10 in a row, then 1 every 5 seconds | 429; the other readers are not slowed |
| A session | 8 hours, or 30 minutes without an action | sign in again; the page, static files, `/media/` and uploads are refused (403), and an open page releases its series within a minute |
| A closed tab | its session can be taken up again for 15 s; on a server with a sign-in its files and results are then removed from memory within a few seconds (ADR-0051) | a new session |
| A signed-out session | ended at once: the server holds it and deletes it (7.4.1) | every copy of its cookie is sent to sign in. A page a copy had already opened ends at once with the app's **Sign out**, at the idle or 8 hour limit after a typed sign-out address |
| Who the reader is, on oauth2-proxy's pages | never: Caddy serves those of the sign-in alone and deletes the headers that name them | 404 |
| A refresh token at Pocket ID | none accepted (10.4.8; our build, deploy/pocket-id/Dockerfile) | refused: a new sign-in |
| The ID token | 1 hour, set by Pocket ID | an open page goes on; a new tab, a reload or a reconnection asks for the passkey |
| Series read at once | 1 for the whole app | the next one waits |
| Working periods of the calendars a file uses, over its dates | 6,000,000 (about 1 GB) | the file is refused, with the calendars named |
| A Dalux export | 5,000,000 cells, 20,000,000 XML elements, 50,000,000 characters of text (numbers included, the XML's indentation not) | the file is refused with a message |
| Memory of the app | 2 GB (`XERSCOPE_MEM_LIMIT`) | the app restarts; everybody signs in again |

- No account is ever locked: a stranger could lock a reader out. The limits are per address, so readers behind one company proxy share
  one (an IPv6 /64 counts as one address).
- What costs: reading an export (about 1 GB for 40 MB while it is parsed) and the first computation of a page. The default 2 GB holds
  one 40 MB export read and one kept, so raise it before adding readers (deploy.md §7).
- Not bounded, by choice: the number of sign-ins and open pages of one reader. A reader could fill the memory; readers are known and named.

## Connections (12.3.3, 13.1.1)

| From | To | How |
|---|---|---|
| The browser | Caddy, on both public names, through Tailscale Funnel and tailscaled, which forward the bytes unopened | HTTPS (HTTP/1.1), TLS 1.3 only, no session ticket, a Let's Encrypt certificate whose P-384 key Caddy holds |
| tailscaled | its Caddy, `127.0.0.1:8080` | the browser's TLS as it arrived, behind a PROXY protocol header with the visitor's address; a connection without that header is refused; it never leaves the network namespace the two containers share |
| Caddy, both | Let's Encrypt | HTTPS: certificate orders and renewals (the challenge comes back on 443, through Funnel) |
| Caddy | oauth2-proxy, the app | TLS, the internal CA only. oauth2-proxy answers TLS 1.3 only; the app also answers 1.2 (no setting), and Caddy and it negotiate 1.3 |
| oauth2-proxy | the session store, on a network of their own | TLS 1.3 only, the internal CA only, one account with a password |
| caddy-auth, oauth2-proxy, issuer-keys (once at each start of the stack) | Pocket ID | TLS 1.3 only, the internal CA only |
| The app's machine (on two machines, each with its own key) | the logs machine | RELP over TLS 1.3 only, each end's certificate checked (ADR-0045) |
| tailscaled | Tailscale's servers | the node's control channel and relays |

The ways out of the stack are tailscaled's and each Caddy's to Let's Encrypt, and, from the host and once a day, the
certificate check's to `api.certspotter.com` (ADR-0046): it sends the two public names, already public in Certificate
Transparency, and lets SSLMate see the host's address ask for them, as Let's Encrypt already does. Tailscale sees each public name, the visitors'
addresses, the times and the sizes, not the requests or the answers ([ADR-0046](adr/0046-the-visitors-tls-ends-in-caddy.md)). It
runs the DNS of `ts.net` and could have a certificate issued for these names and lead visitors elsewhere: an active attack,
which the public Certificate Transparency logs show, not a silent reading.

That tailscaled cannot read holds by configuration, not by construction: it holds no key of the served certificate, but it
runs on this host, holds the node key and receives all of port 443. A compromised or reconfigured tailscaled could get its own
certificate and end the TLS on the host. It would show in Certificate Transparency, and, from an unmodified tailscaled, as
files in `/var/lib/tailscale/certs`, which the [checklist of deploy.md](deploy.md) looks for.

The app, oauth2-proxy, the session store and Pocket ID have no route to the internet. The app calls no other service.
On two machines ([deploy.md](deploy.md) §13), Caddy's three hops, to the app, oauth2-proxy and Pocket ID, cross the firewall
in the same TLS; the services know the relay by its address, not by a certificate.

## One physical machine (ANSSI-PA-066)

By default the stack runs on one machine: tailscaled, both Caddys, the app, oauth2-proxy, the session store and Pocket ID are
containers of one kernel. ANSSI-PA-066 v3 advises against a web server and its reverse proxy on one machine (p. 17), allows
virtualisation only for services of the same security needs and exposure (R11, p. 17), recommends equipment dedicated to each
zone (R12, p. 17), and rules out one device for the inner and the outer firewall (R13, p. 20). No layout below follows them all.

| Layout | A kernel to escape between the relay and the services | A firewall between them | p. 17, R11, R12 | R13 | Hardware failure, hypervisor, side channels |
|---|---|---|---|---|---|
| One machine (the default) | the same kernel | no: Docker's networks | open | open | open |
| Two virtual machines ([ADR-0048](adr/0048-the-relay-and-the-services-on-two-machines.md), [deploy.md](deploy.md) §13): the relay (tailscaled, both Caddys) and the services | yes | yes | open | open | open |
| The same files on two physical machines | yes | yes | closed for the relay | open | closed between the two; still no redundancy |

On two machines, whoever takes the relay has no secret of the services, no export file, no account: they cannot make a session
nor sign an ID token. What stays open:

- A hijacked relay reads what the connected readers read, since their TLS ends there, for as long as it is not found.
- It may take a login link as it passes, or use an administrator's open session. After a hijack: new prefixes, the relay
  built again with new keys, and a review of the accounts, the passkeys and the API keys in Pocket ID.
- An ID token it saw stays good against the app after a sign-out made by the address alone: up to 8 hours after the
  sign-in. The app's **Sign out** ends it at once.
- It reaches the app, oauth2-proxy and Pocket ID themselves: a flaw in one of them that needs no sign-in is within its reach.
- The services believe the visitors' addresses it gives: the limits per address do not bind it. A login code has 12
  characters for that reason.
- One server, one hypervisor, one firewall: whoever takes the server or the hypervisor has both machines, and a firewall
  taken or misconfigured no longer separates them.
