# Deployment guide: a Linux host with Docker Compose

Target: a few readers outside the home network, on laptops that can install nothing, reach
`https://xerscope.<tailnet>.ts.net/<random>/`, each signing in with their own passkey
(ADR-0031). The host publishes no port; visitors come in through Tailscale Funnel, and their TLS ends
in Caddy: Tailscale forwards bytes it cannot read ([ADR-0046](adr/0046-the-visitors-tls-ends-in-caddy.md)). The guide
describes one machine; §13 says what changes on two, a firewall between them.

Both names answer TLS 1.3 only. A reader needs a current browser; at the least Chrome 70, Edge 79, Firefox 63 or
Safari 14 (iOS 12.2), the first with TLS 1.3 ([caniuse](https://caniuse.com/tls1-3)). A company proxy that opens TLS
must speak TLS 1.3 towards the name.

```
GitHub Actions ──push──▶ ghcr.io/xerscope/xerscope:<tag>, xerscope-caddy:<tag>, xerscope-tailscale:<tag>, xerscope-oauth2-proxy:<tag>, xerscope-pocket-id:<tag> (private: docker login, §2)
                                   │ docker compose pull
      ┌──────────────────── project "xerscope" on the host ───────────────────────┐
      │ tailscale (Funnel) ◀─ https ── reader's browser ── https ─▶ tailscale-auth│
      │   └─ TCP ─▶ caddy :8080 (TLS ends; limits, sign-in)     caddy-auth ◀┘     │
      │        ├─ TLS ─▶ oauth2-proxy (readers file) ─ TLS ─▶ pocket-id           │
      │        │            └─ TLS ─▶ sessions (Valkey, in memory)                 │
      │        └─ TLS ─▶ xerscope ─ <exports folder>:ro              (passkeys)   │
      └───────────────────────────────────────────────────────────────────────────┘
```

Ten containers. Eight stay up: Tailscale and Caddy twice (the app's node and the identity node), the app,
oauth2-proxy, its session store (`sessions`) and Pocket ID. `issuer-keys` runs once each time the stack is started, then stops; `lexicon-init` runs on demand only (§10),
`up` leaves it out. Both run the app's image. The five images are built here by
`.github/workflows/image.yml` (the last job, `publish`, of the `tests` workflow): the app, Caddy with the `rate_limit` module
(`deploy/caddy/Dockerfile`; the stock caddy image has no such module), and Tailscale, oauth2-proxy and Pocket ID, each its pinned release with the binaries compiled
again on a Go and a golang.org/x/net that carry the fixes the release lacks (`deploy/<name>/Dockerfile`). The session store is
the Valkey project's own image, pinned by digest in `compose.yaml` and pulled from Docker Hub (ADR-0031). Each build is tagged `latest` (main and a final release `vX.Y.Z`), `sha-<short>` (its commit) and, from a git tag
`v1.0.0-rc.1`, `1.0.0-rc.1`; `latest` is the compose default for the first start, the host then runs a
release tag or a digest (§7).

## 1. The host

- A Linux machine on x86-64, which may be a virtual one (for example under Proxmox): the images are built for
  `linux/amd64` only.
- Docker Engine and its Compose plugin (`docker compose version` answers), started at boot
  (`systemctl is-enabled docker`): every service but `issuer-keys` (`on-failure:5`) and `lexicon-init` has `restart: unless-stopped`.
- `openssl`, for `pki.sh` and the random values (§3).
- Whoever can run `docker` is root on the host in practice: keep the `docker` group to yourself.

The commands below run from the project folder, `/opt/xerscope` in this guide. Two of them come back often:

| In this guide | Command |
|---|---|
| **Recreate the stack**: `.env`, a mounted file, a secret or a certificate changed | `docker compose up -d --force-recreate` |
| **Read a log** | `docker compose logs <service>` |

A plain `docker compose up -d` leaves a container as it is when only the content of a mounted file changed.

## 2. Pre-flight (from your PC, once)

1. **Image published.** GitHub → Actions → `tests` → last run on `main` green, its `publish`
   jobs (`image.yml`, one per image) included. Package list: `github.com/orgs/Xerscope/packages`.
2. **Log in to ghcr.io.** The packages `xerscope`, `xerscope-caddy`, `xerscope-tailscale`, `xerscope-oauth2-proxy` and
   `xerscope-pocket-id` are private. On each machine that pulls them, as the account that runs `docker compose`:
   `docker login ghcr.io -u <github-login>`, and at the password prompt a personal access token (classic) that has
   `read:packages` only ([GitHub, container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)).
   When the token expires, log in again.
3. **Pull it somewhere that is not the CI.**

   ```bash
   docker pull ghcr.io/xerscope/xerscope:latest
   docker run --rm ghcr.io/xerscope/xerscope:latest --help          # distroless: no shell, only the CLI
   docker inspect ghcr.io/xerscope/xerscope:latest \
     --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'   # = commit sha
   docker run --rm ghcr.io/xerscope/xerscope-caddy:latest caddy list-modules | grep rate_limit
   ```

## 3. Secrets, sign-in and readers

Do §4 (the files on the host) and §5 (the app's account) first: the scripts below are among those
files, and `pki.sh` takes the account's uid.

Nothing below is a password: readers sign in with a passkey (a key on their laptop or phone,
unlocked by its PIN or fingerprint), held by Pocket ID; oauth2-proxy keeps their session; Caddy
asks oauth2-proxy on every request (ADR-0031).

**Internal CA**, once a year, as root in the project folder:

```bash
sh pki.sh <app-uid>     # XERSCOPE_UID, 65532 by default: writes pki/, the CA key deleted at the end
```

Every hop between containers is TLS, each client trusting this CA only ([security.md](security.md)).
`openssl x509 -enddate -noout -in pki/app.crt` gives the expiry of the four certificates; before it, run the script again and
recreate the stack. The certificates of the two public names are not among them: each Caddy orders its own from Let's Encrypt.

**Their folders**, once, as root in the project folder:

```bash
mkdir -p caddy-data/app caddy-data/auth
chown 65532 caddy-data/app caddy-data/auth && chmod 700 caddy-data/app caddy-data/auth
```

Each holds a certificate, its key and the ACME account: kept across restarts and updates, part of the backup. Let's Encrypt gives
5 certificates per name per 7 days, so do not delete them to "start clean". Without the folder the stack does not start.

**Three random values**, files in `secrets/` (never in `.env`: `docker inspect` prints variables):

```bash
mkdir -p secrets && cd secrets
openssl rand 32 > cookie_secret        # 32 raw bytes, no newline: oauth2-proxy's AES key (16, 24 or 32 bytes, read as is)
openssl rand -base64 32 > idp_encryption_key                  # Pocket ID encrypts its keys with it
touch oidc_client_secret                                      # filled at step 3 of "First start" below
chown 65532 * && chmod 600 *
cd .. && sh sessions.sh      # the password of the session store: secrets/sessions_client and sessions_acl
```

**Readers**: `readers/emails.txt`, one reader's `sub` per line: the identifier Pocket ID gave
their account, never given to another one (ASVS 10.5.2). The file keeps its old name; it holds no
email any more. A comment goes on its own line, `#` in the first column. oauth2-proxy rereads the
file when it changes and checks it on every request; the app checks it at every click and every
HTTP request. Removing a line locks that reader out at once, open pages included (ASVS 7.4.2).

```text
# Ann
3f0c1d2e-0000-4000-8000-000000000001
```

A line that is not one `sub` (a comma, a comment after the `sub`, an email) lets nobody in, and the
app's log gives its number (`readers file: line(s) [2] ignored`), never its content. Do not leave a
comma: it can stop oauth2-proxy from reading the whole file. A running oauth2-proxy then keeps the
list it had before the edit, so a reader you added cannot sign in. One that starts or restarts with
such a file (host reboot, stack recreated) loads no reader: **nobody** gets in, the administrator
included, until the line is fixed, while the app's log only says that this line is ignored. Fix
every line the app's log names before you recreate the stack. A quote outside a comment locks
**everybody** out of the app until it is removed, since it can join lines for oauth2-proxy. Save the
file as UTF-8 without a byte order mark.

**A reader's `sub`** is the account's identifier in Pocket ID: the last part of the address of the
account's page (Users → the account: `.../settings/admin/users/<sub>`), or the `id` field of the
API:

```bash
curl -s -H "X-API-Key: <api-key>" -H "Cookie: __Host-xerscope-pass=<random-2>" \
  https://xerscope-auth.<tailnet>.ts.net/api/users
```

A new Pocket ID database (a restore from nothing) gives new accounts and new `sub` values.

**Moving a readers file from emails to subs** (a stack set up before the `sub`). The order matters:
done this way, every reader listed today keeps their access and nobody else gets it.

1. **Before the update**, under each email add a line with that reader's `sub`. Keep the emails.
   The running stack compares emails and matches no `sub` line. Comments stay on their own lines.
2. **Update** `compose.yaml` and the images together (§7), then `docker compose up -d`. Everybody
   signs in once more, as after any restart.
3. **Check**: `docker compose config | grep oidc-email-claim=sub` prints the flag; each reader
   signs in; the app's log names the email lines as ignored. That shows both oauth2-proxy and the
   app now read the `sub`. Until both do, a reader needs both lines, and removing a reader means
   removing both.
4. **Delete the email lines.** Do not do this before step 3: a service still on the old version
   would then let nobody in.

**Pocket ID's data**: `mkdir pocket-id-data && chown 65532 pocket-id-data && chmod 700
pocket-id-data`. It holds the accounts and passkeys: back it up, encrypted; lost,
every reader enrols again.

**Which device makes a passkey.** A phone (fingerprint, face), Windows Hello, a Mac, Chrome or Edge
on a PC (which can also use the phone through a QR code), a password manager's extension
(Bitwarden, 1Password), a USB security key. Firefox on Linux knows USB keys only: it asks to "touch
your security key" and stops there. Create the first passkey on a phone.

From a Linux PC (Arch and the like): `openssl rand -hex 12` gives `XERSCOPE_AUTH_PATH`, `curl`
enrols the readers (step 2 below), and the admin pages open in any browser. To sign in there with
the phone's passkey, use Chromium or Chrome ("Use a phone or tablet", then scan the QR code): it
needs Bluetooth on both devices (`bluez`, `systemctl start bluetooth`) and the phone near the PC.
Without Bluetooth, keep a second passkey in a password manager's extension instead.

**First start of the identity node** (before the readers get the address):

Pocket ID answers only through its secret entry, `XERSCOPE_AUTH_PATH` (`openssl rand -hex 12`,
another value than the app's prefix): `https://xerscope-auth.<tailnet>.ts.net/<random-2>/...`
sets a pass cookie for a day and goes on to Pocket ID; any request without the entry or the
cookie answers 404. The entry sends the browser on to the same address without the prefix, with
the cookie: `/<random-2>/settings` lands on `/settings`. Readers never type it (oauth2-proxy sends
them through it); you use it for the admin pages: `https://xerscope-auth.<tailnet>.ts.net/<random-2>/settings`.
A script calls the API with the cookie itself (`-H "Cookie: __Host-xerscope-pass=<random-2>"`).

1. Start the stack (§6) with `readers/emails.txt` holding one comment line (your `sub` exists only
   once your account does) and `XERSCOPE_OIDC_CLIENT_ID=pending` (the client exists only after step 3; oauth2-proxy starts
   with the placeholder). Open `https://xerscope-auth.<tailnet>.ts.net/<random-2>/setup` at once,
   on your phone, and register your admin passkey (the first account is the admin; do it before
   anyone else could). `/setup` exists only while there is no account: an account created without
   its passkey is started again by `docker compose down`, emptying `pocket-id-data/` and starting the stack again.
   Then add your own `sub` to `readers/emails.txt` if you read the app yourself.
2. Pocket ID → Settings → API keys → create one, expiring in a day, for the steps below.
3. OIDC clients → Add: name `xerscope`; callback URL exactly
   `https://xerscope.<tailnet>.ts.net/<random>/oauth2/callback`; **PKCE on**; public client off;
   "Requires reauthentication" on; refresh token lifetime **1 minute**, access token lifetime
   **15 minutes** (oauth2-proxy never refreshes: the 8 h session is its own cookie, and this stack's Pocket ID accepts no refresh token from any client). Under
   "Allowed user groups", a group `xerscope-readers` you are a member of (User Groups → Add):
   Pocket ID then refuses anyone outside it ("You are not allowed to access this service"), a
   second list beside `readers/emails.txt`. Copy the
   client id into `.env` (`XERSCOPE_OIDC_CLIENT_ID`) and the secret into `secrets/oidc_client_secret`
   without a newline (oauth2-proxy reads the file as is: `echo` would add one to the secret),
   then recreate the stack:

   ```bash
   printf '%s' '<secret>' > secrets/oidc_client_secret && chown 65532 secrets/oidc_client_secret && chmod 600 secrets/oidc_client_secret
   ```

**Enrol a reader** (no email anywhere: ASVS 6.3.6):

1. Pocket ID → Users → Add (their email, **required** although Pocket ID v2 makes it optional:
   the app refuses an ID token without one and shows it on "My sessions"; it identifies nobody),
   then add them to the group `xerscope-readers`; add the account's `sub` to `readers/emails.txt`.
2. Call the reader to confirm it is them, then create a one-time login code of **20 minutes**
   (the admin page's shortest choice is one hour; the API takes any duration). It has 12 characters
   whatever its duration (`deploy/pocket-id/Dockerfile`), the only length caddy-auth lets through:

   ```bash
   curl -s -X POST -H "X-API-Key: <api-key>" -H "Content-Type: application/json" -d '{"ttl": 1200}' \
     -H "Cookie: __Host-xerscope-pass=<random-2>" \
     https://xerscope-auth.<tailnet>.ts.net/api/users/<user-id>/one-time-access-token
   ```

   It returns a token. Send `https://xerscope-auth.<tailnet>.ts.net/<random-2>/lc/<token>` by a
   channel other than the call (Teams, SMS): the entry in front, or the link answers 404. It
   signs them in once; they register **two** passkeys (laptop and phone) on their account page.
   Not by email: Outlook's Safe Links and Teams' preview open the link before the reader does.
3. A lost passkey: the same steps, after the same call (ASVS 6.4.4). Break-glass for your own
   admin account: `docker compose exec pocket-id /app/pocket-id one-time-access-token <you>`;
   open the link it prints with `/<random-2>` in front of `/lc/`.

**Remove a reader**: delete their line in `readers/emails.txt` (effective at once), then disable
the account in Pocket ID.

**End a reader's sessions, not their access**: delete their line, wait for `sessions ended, reader
removed from the readers file` in the app's log (it comes at the next click of any reader), then put
the line back: they sign in again with their passkey. Another reader must stay in the file, since a
file without any ends nothing for good; alone, restart the app instead.

Secret URL prefix — `openssl rand -hex 12` → `<random>` (24 hex chars, 96 bits). Internet
scanners find every new `*.ts.net` name within seconds (the certificate is in the public CT
logs); Caddy answers 404 to every path outside `/<random>/` before the sign-in, and
its log never holds the prefix (request line, Referer and redirect are redacted).

Tailscale admin console:

- Access controls:
  `"tagOwners": { "tag:xerscope": ["autogroup:admin"] }` and
  `"nodeAttrs": [{ "target": ["tag:xerscope"], "attr": ["funnel"] }]`.
  The default policy rule (source `*`, in `acls` or `grants`) lets tagged nodes reach every device of the tailnet: a
  compromised `xerscope` container would reach your PC. Narrow its source to user devices,
  which excludes tagged nodes:
  `"grants": [{ "src": ["autogroup:member"], "dst": ["*"], "ip": ["*"] }]`.
  Funnel does not depend on grants. Machines → `xerscope` → Access then lists no
  destination.
  A test makes Tailscale refuse to save a later policy that lets tagged nodes reach one of the
  destinations it lists; it cannot cover every port or device
  ([policy file tests](https://tailscale.com/docs/reference/syntax/policy-file#tests)).
  With your login in place of `<login>`:
  `"tests": [{ "src": "tag:xerscope", "deny": ["<login>:22", "<login>:445", "tag:xerscope:443"] }]`.
- Settings → Keys → Generate auth key, twice (`TS_AUTHKEY` and `TS_AUTHKEY_AUTH`, one per
  node): **Reusable: no, Ephemeral: no, Pre-authorized: yes, Tags: `tag:xerscope`**.
  Non-ephemeral so the nodes (and their URLs) survive restarts; the identity node's name is
  final, since passkeys are bound to it.
- DNS → MagicDNS and HTTPS certificates **on**: Funnel needs it, and the names come from it. tailscaled asks for no certificate.

A key or a prefix pasted anywhere else than the host (chat, ticket, screenshot) is burned:
revoke the key, change the prefix.

## 4. Files on the host

The project folder (`/opt/xerscope`) is a copy of the `deploy/` folder of the repository:

| On the host | Edit |
|---|---|
| `compose.yaml` | nothing |
| `compose.relay.yaml`, `compose.services.yaml` | nothing: used on two machines only (§13) |
| `Caddyfile`, `Caddyfile.auth` | nothing (the prefix comes from the environment); readable by everyone (`chmod 644`, like `pki/ca.crt`): Caddy runs as uid 65532 |
| `pki.sh` | nothing: run once a year (§3); `pki/` is what it writes |
| `sessions.sh` | nothing: run once (§3); it writes two files of `secrets/` |
| `caddy-data/` | create `app/` and `auth/` in it (§3); Caddy writes the rest |
| `issuer_keys.py` | nothing: readable by everyone (`chmod 644`), the `issuer-keys` service runs it at each start of the stack |
| `secrets/`, `readers/`, `pocket-id-data/` | create them (§3) |
| `tailscale-serve.json` | nothing |
| `caddy/` | not used on the host: the Caddy image is pulled (`xerscope-caddy`), never built there |
| `.env.example` | nothing: the template of `.env` (§6) |
| `tailscale/` | not used on the host: the Tailscale image is pulled (`xerscope-tailscale`), never built there |
| `oauth2-proxy/`, `pocket-id/` | not used on the host: their images are pulled (`xerscope-oauth2-proxy`, `xerscope-pocket-id`), never built there |
| `logs/` | the files that send the logs to a second machine, and the daily check of the certificates (§12) |
| `lexicon/` | create it with `generated/` and `curated/` in it, owned by the app's account (§10) |

Add a `.env` from `.env.example` (§6). A required variable left out stops the start with
`required variable XERSCOPE_PATH is missing a value: secret URL prefix` (the same, each with its
own message, for `XERSCOPE_AUTH_PATH`, `XERSCOPE_HOST`, `XERSCOPE_AUTH_HOST` and
`XERSCOPE_OIDC_CLIENT_ID`). `.env` holds keys in clear: `chmod 600 .env`, and `chmod 700` on the
project folder.

## 5. The exports folder

A folder that holds only the exports to show (`/srv/xerscope/exports` in this guide), where the weekly
`.xer` are dropped; sub-folders are not read. Mounted read-only: the app cannot alter or delete
anything. The app runs as a dedicated account without a login, the only one besides yours that can
read the folder:

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin xerscope
sudo install -d -o <you> -g xerscope -m 2750 /srv/xerscope/exports   # you write, the app reads, nobody else
id xerscope                                                          # its uid and gid
```

Then `XERSCOPE_UID` and `XERSCOPE_GID` in `.env`, and the same uid for `pki.sh` (§3). A file dropped
there must stay readable by the group (`chmod 640`). Without the two variables the app runs as uid
65532, which has no right on that folder: the page shows no file and the log says `Permission denied`.

Paths are case-sensitive: `/srv/xerscope/Exports` and `/srv/xerscope/exports` are two folders.

A standard of your own (a `.toml`, docs/standards.md "Your own standard") goes in the same
folder: `XERSCOPE_STANDARDS` points at it, the XER reader keeps the `.xer` files only and the
standards loader the `.toml` files only. It is read at each page draw, no restart needed, and listed on the Schedule
health, Audit and Overview pages for every visitor; a wrong file is reported under the standard
picker, the exports still load.

A baseline other than an update's own comes from the same folder: one of its updates, a P6 XML
export placed there, or the file `XERSCOPE_BASELINE` names (commented out in `deploy/compose.yaml`).

The visitor reads this folder and nothing else: `XERSCOPE_DATA_LOCKED` removes the files
window's field that takes a path and the XER uploads (exports and baseline: one parsed 40 MB export
takes about 1 GB, so a few uploads would exhaust the app's memory cap, §7). New weeks go in
the exports folder. The uploads left are small files held in the session only, each capped at
1 MB (`STREAMLIT_SERVER_MAX_UPLOAD_SIZE`): on the Schedule health page a standard (.toml) and the
counts of a P6 Check Schedule report (.csv), and on the Debug page, when it is on (§9), a P6
Activities export (.csv); on the Site items page a Dalux list export (.xlsx) and its column file (.toml); on
the Report page a layout (.toml). A Dalux export over 1 MB is refused here: read it with `xerscope dalux` on a
workstation, or export a filtered list. A lexicon file sent as a standard is refused (no `[standard]` table) and
never read by the Ask field, which reads the host's folder only (§10).
A message from the browser is capped at 1 MB (`STREAMLIT_SERVER_MAX_WIDGET_STATE_SIZE`); the
Ask sentence is cut at 300 characters by the page itself. An error shows no traceback on the page
(`STREAMLIT_CLIENT_SHOW_ERROR_DETAILS`), only in the log.

## 6. Create the project

First the **`.env`** in the project folder, next to `compose.yaml`: the lines of
`deploy/.env.example`. A missing `XERSCOPE_PATH`, `XERSCOPE_AUTH_PATH`, `XERSCOPE_HOST`,
`XERSCOPE_AUTH_HOST` or `XERSCOPE_OIDC_CLIENT_ID` stops the start with its name (§4); `TS_AUTHKEY` and
`TS_AUTHKEY_AUTH` default to empty (a node already in its volume needs none),
`XERSCOPE_EXPORTS` to `../exports` and `XERSCOPE_LEXICON_DIR` to `./lexicon`, so check those by eye.

```
TS_AUTHKEY=tskey-auth-...              # first start only (TS_AUTH_ONCE): once the node is up, delete this line and the key in the admin console
TS_AUTHKEY_AUTH=tskey-auth-...         # the same, for the identity node
XERSCOPE_HOST=xerscope.<tailnet>.ts.net
XERSCOPE_AUTH_HOST=xerscope-auth.<tailnet>.ts.net
XERSCOPE_PATH=<random>                 # no slashes
XERSCOPE_AUTH_PATH=<random-2>          # Pocket ID's entry (§3), another value, no slashes
XERSCOPE_OIDC_CLIENT_ID=<client-id>    # §3, first start, step 3
XERSCOPE_EXPORTS=/srv/xerscope/exports      # exact case
XERSCOPE_UID=<uid>                          # the dedicated account (§5)
XERSCOPE_GID=<gid>
# XERSCOPE_IMAGE=ghcr.io/xerscope/xerscope:1.0.0-rc.1@sha256:<digest>      # the build to run, pinned (§7)
# XERSCOPE_CADDY_IMAGE=ghcr.io/xerscope/xerscope-caddy:1.0.0-rc.1@sha256:<digest>   # the same for Caddy (§7, §8)
# XERSCOPE_MEM_LIMIT=2g                     # the app's memory cap (§7)
# XERSCOPE_LOAD_WORKERS=1                  # files read at once (§7)
# XERSCOPE_DEBUG_PAGE=1                    # the Debug page, for a diagnosis only (§9)
# XERSCOPE_LEXICON_DIR=<folder>           # the Ask lexicon folder (§4, §10); default ./lexicon
```

Then:

```bash
docker compose config --quiet     # nothing printed: the file and its variables are valid
docker compose pull
docker compose up -d
docker compose ps -a     # -a: issuer-keys, which has exited
```

Expected after ~40 s, in the log of each service:

1. `xerscope`: `You can now view your Streamlit app`. The `/_stcore/health` check turns
   the container *Healthy*.
2. `tailscale`: `Serve config loaded`, then `funnel` lines. No `funnel: not permitted` (ACL
   step missed) and no `permission denied` on `/var/lib/tailscale` (a host folder from an older
   compose: use the named volume, §11).
   Admin console → Machines → `xerscope`, tag `xerscope`, Funnel badge.
3. `caddy`: `serving initial configuration`, then `certificate obtained successfully` for the public name. Nothing listening on the host: `ss -ltn`
   shows no 8080 nor 8501; the project's networks are Docker bridges only.
4. `issuer-keys`: `issuer keys written to /issuer/jwks.json`, then *Exited (0)*: it runs once each time
   `docker compose up` starts the stack, not at a reboot of the host, and that is its normal state. After a rotation of
   Pocket ID's key, a reboot is not enough: `docker compose up -d issuer-keys`. `pocket-id`: `Server listening`; `oauth2-proxy`: `HTTPS: listening on [::]:4443`;
   `sessions`: `Ready to accept connections tls`;
   `caddy-auth`: the same two lines as `caddy`, for its name.
5. From a phone on mobile data: `https://xerscope.<tailnet>.ts.net/<random>/` — trailing
   slash included (the page's relative asset URLs need it) → Pocket ID asks for the passkey →
   the app, a "Sign out" link in its sidebar. The same name without the prefix must answer 404.

First certificates: each Caddy orders its own from Let's Encrypt at the start, which checks the name through Funnel. Until it
has it, the browser gets a TLS error. A failure is an `error` line in that Caddy's log and is tried again after 1, 2, 2, 5 then
10 minutes and longer; nobody is told otherwise. If none comes, see "Moving the end of TLS into Caddy", "To go back" (§7).

Once the node is up, the auth key has done its work (`TS_AUTH_ONCE`): delete the `TS_AUTHKEY`
line from `.env`, recreate the stack, and revoke the key in the admin console (Settings
→ Keys). Then check that the container no longer carries it:

```bash
docker inspect <tailscale-container> --format '{{.Config.Env}}'   # TS_AUTHKEY= (empty) or absent; never tskey-auth-...
```

`docker inspect` shows every environment variable of a container to anyone who can run it,
which is why the key leaves the file as soon as the node exists.

## 7. Update, rollback, change a secret

Nothing auto-updates: an update is a decision.

| Want | Do |
|---|---|
| new app, Caddy, Tailscale, oauth2-proxy or Pocket ID build | the new digests in `.env` (next row), then `docker compose pull && docker compose up -d` (recreates from the new images; the node state is kept, the URL does not change) |
| pin a build | `.env`: `XERSCOPE_IMAGE=ghcr.io/xerscope/xerscope:1.0.0-rc.1@sha256:<digest>` (and `XERSCOPE_CADDY_IMAGE`, `XERSCOPE_TAILSCALE_IMAGE`, `XERSCOPE_OAUTH2_PROXY_IMAGE`, `XERSCOPE_POCKET_ID_IMAGE`; the session store's is pinned in `compose.yaml`), `docker compose pull && docker compose up -d`; how to read the digest and bump it: below. Rollback = the previous digest, the same commands |
| a new reader, a reader gone | §3 "Enrol a reader", "Remove a reader": nothing to recreate |
| sign everybody out | `docker compose restart sessions xerscope`: the sessions are in the store's memory alone; the app's restart closes the pages already open, which never ask the store again |
| new `deploy/` files (a merged PR changed `Caddyfile`, `compose.yaml`, `issuer_keys.py` or `tailscale-serve.json`) | copy the changed files over the ones in the project folder, keep `.env`, add any new variable from `.env.example`, recreate the stack |
| Pocket ID's signing key rotated | recreate the stack: `issuer-keys` copies the new public key, everybody signs in again |
| certificates near expiry | `sh pki.sh <app-uid>` (§3), recreate the stack |
| from a stack whose `tailscale-serve.json` says `"HTTPS": true` | the visitor's TLS ends in Caddy: "Moving the end of TLS into Caddy", below |
| new prefix | `.env` → `XERSCOPE_PATH`, recreate the stack; the old URL goes 404 at once. Then replace the callback URL of the client in Pocket ID (§3, "First start of the identity node", step 3): until then every sign-in ends at `invalid redirect URI` |
| new entry for Pocket ID | `.env` → `XERSCOPE_AUTH_PATH`, recreate the stack; old pass cookies and links stop working, readers see nothing (oauth2-proxy takes the new one) |
| new Tailscale key | only for a new node: `docker compose down`; in the admin console, Machines, remove the old machine; `docker volume rm xerscope_tailscale-state` (the identity node: `xerscope_tailscale-auth-state`); new key in `.env`, `TS_AUTHKEY` (the identity node: `TS_AUTHKEY_AUTH`); `docker compose up -d`. The order matters: while the old machine is there, the new one is named with `-1` and keeps that name ([Tailscale, machine names](https://tailscale.com/docs/concepts/machine-names)); a `-1` already there: §11. |

### Adding the session store to an existing stack

oauth2-proxy keeps the sessions on the server (ADR-0031). A stack whose visitors' TLS still ends in tailscaled follows
"Moving the end of TLS into Caddy", below, which does this too. Otherwise, in the project folder, as root: copy
`compose.yaml`, `Caddyfile`, `Caddyfile.auth`, `pki.sh` and `sessions.sh` from `deploy/` over the old ones,
`chmod 644 Caddyfile Caddyfile.auth`, run `sh sessions.sh` and `sh pki.sh <app-uid>` (a certificate for `sessions`), then
`docker compose pull && docker compose up -d --force-recreate`. Every reader signs in again.

Where a logs machine runs (§12), copy `logs/send.conf` to the app's machine and `logs/receive.conf` to the logs one again,
put your addresses back in them, `systemctl restart rsyslog` on each, and set up the daily check of the certificates.

### Moving the end of TLS into Caddy

Such a stack ends the visitors' TLS in tailscaled. The names, the URL, the passkeys and `.env` do not change. In the project
folder, as root, the app's node first:

1. If `readers/emails.txt` still lists emails, add each reader's `sub` first (§3, "Moving a readers file from emails to
   subs", step 1). Make the two `caddy-data/` folders (§3). Copy `compose.yaml`, `Caddyfile`, `Caddyfile.auth`,
   `tailscale-serve.json`, `issuer_keys.py`, `pki.sh` and `sessions.sh` from `deploy/` over the old ones, then
   `chmod 644 Caddyfile Caddyfile.auth issuer_keys.py`. If `secrets/sessions_client` is missing, run `sh sessions.sh`.
   If `pki/` holds no `app.crt`, `oauth2.crt`, `idp.crt` or `sessions.crt`, run `sh pki.sh <app-uid>`. A logs machine
   gets its new files too ("Adding the session store to an existing stack", above).
2. `docker compose pull && docker compose up -d --force-recreate tailscale caddy`. Wait for `certificate obtained successfully`
   in `docker compose logs caddy`.
3. The same for the identity node: `docker compose up -d --force-recreate tailscale-auth caddy-auth`, its log.
4. `docker compose up -d --force-recreate` for the rest, then sign in.
5. **Delete tailscaled's old keys**, valid until their certificates expire:
   `docker compose exec tailscale rm -r /var/lib/tailscale/certs` and the same on `tailscale-auth`; then
   `rm -f pki/caddy.crt pki/caddy.key pki/caddy-auth.crt pki/caddy-auth.key`. Backups made before this still hold them.

**What a reader needs**: a browser that speaks TLS 1.3, which is Chrome 70, Edge 79, Firefox 63, Safari 14 or iOS 12.2, or later
([caniuse.com/tls1-3](https://caniuse.com/tls1-3)). Internet Explorer cannot connect, nor can a reader behind a company proxy that
inspects traffic in TLS 1.2 only: try the URL from that network first.

**To go back**, restore the old `compose.yaml`, Caddyfiles, `tailscale-serve.json` and `pki.sh`, run `sh pki.sh <app-uid>` and
recreate the stack. tailscaled asks for its own certificate again. Keep `caddy-data/`.

### Pinning and upgrading the image

`compose.yaml` defaults to `:latest` so a first start needs no value, but `latest` moves with
every merge to `main` and every final release, and a tag (`latest`, `sha-<short>`, `1.0.0-rc.1`) can be pushed again by
whoever holds a push token. The host runs a digest: the content hash of the image index,
which cannot change. A release tag in front of it (`1.0.0-rc.1@sha256:…`) keeps the line readable;
Docker checks the digest only.

Read the digest of a published build, from a PC:

```bash
# the image index (multi-arch manifest list) of a tag, without pulling it
docker buildx imagetools inspect ghcr.io/xerscope/xerscope:1.0.0-rc.1 | head -3        # Digest: sha256:...
# or from the registry API, no Docker needed (curl asks for the read:packages token of §2)
TOKEN=$(curl -s -u <github-login> 'https://ghcr.io/token?scope=repository:xerscope/xerscope:pull' | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
curl -sI -H "Authorization: Bearer $TOKEN" -H 'Accept: application/vnd.oci.image.index.v1+json' \
  https://ghcr.io/v2/xerscope/xerscope/manifests/1.0.0-rc.1 | grep -i docker-content-digest
# or, after a pull: docker inspect ghcr.io/xerscope/xerscope:1.0.0-rc.1 --format '{{index .RepoDigests 0}}'
```

The `publish` job of the `tests` run prints the same value (`pushing manifest for …@sha256:…`), and the GitHub
package page (Packages → `xerscope` → the tag) shows it. Before pinning, check who built it (`gh` signed in, and
`docker login ghcr.io` done, §2):

```bash
gh attestation verify oci://ghcr.io/xerscope/xerscope@sha256:<digest> --repo Xerscope/Xerscope --signer-workflow Xerscope/Xerscope/.github/workflows/image.yml   # the commit and the workflow run
docker buildx imagetools inspect ghcr.io/xerscope/xerscope@sha256:<digest> --format '{{json .Provenance}}'   # BuildKit's SLSA provenance
docker buildx imagetools inspect ghcr.io/xerscope/xerscope@sha256:<digest> --format '{{json .SBOM}}'         # the SPDX SBOM
```

A release is cut on `main` by its maintainer: `CHANGELOG.md` gets the version and the date,
then `git tag v1.0.0-rc.1 && git push origin v1.0.0-rc.1`; the tag runs `tests`, whose last job, once
every other passed, calls `image.yml`, which publishes
`ghcr.io/xerscope/xerscope:1.0.0-rc.1` and the four others, `xerscope-caddy:1.0.0-rc.1` to `xerscope-pocket-id:1.0.0-rc.1` (and
the Docker Hub copies). A final release `vX.Y.Z` also moves `latest`; a candidate such as `v1.0.0-rc.1` does not. A
release cut from an older commit takes `latest` back until the next push to `main`. Nothing but a tag on `main` publishes a version.

**Each publication is approved by hand.** The `publish` job names the environment `publish`; the repository's
administrator protects it once, on GitHub, under Settings → Environments → `publish` (**New environment** while
no run has created it):

- **Required reviewers**: who approves. Leave **Prevent self-review** off if that person also merges.
- **Deployment branches and tags** → **Selected branches and tags**: the branch `main` and the tags `v*`.

Until then the environment is empty and a push to `main` publishes without waiting. Afterwards each run stops
before `publish` until it is approved (Actions → the run → **Review deployments**). Publications go one at a
time: answer the oldest first. The two Docker Hub secrets (§8) may be moved from the repository to this
environment; `tests.yml` passes them by name either way.

To bump: read the new release's digest as above, replace the `XERSCOPE_IMAGE`,
`XERSCOPE_CADDY_IMAGE`, `XERSCOPE_TAILSCALE_IMAGE`, `XERSCOPE_OAUTH2_PROXY_IMAGE` and
`XERSCOPE_POCKET_ID_IMAGE` lines in `.env` (they move together: a bump of a
`deploy/<name>/Dockerfile` is a new build of that image), copy any changed `deploy/`
file (the table above), then `docker compose pull && docker compose up -d --force-recreate`. Keep the
previous lines in a note: rolling back is putting them back and running the same command.
`docker ps --format '{{.Image}}'` shows what runs.

Release bumps: Dependabot opens a PR on the pinned images of `deploy/<name>/Dockerfile`. After merge, a
bump is a new `xerscope-<name>` image (update it as above). Tailscale, oauth2-proxy and Pocket ID are
compiled from their release's source: the version named in the build stage is bumped by hand on that
PR (`tests/test_docker.py` refuses two different releases). A scan finding with a fix is built in,
never excepted; once a release carries the fixes, its published image is enough again. The `caddy-ratelimit` version in
`deploy/caddy/Dockerfile` is bumped by hand, with the caddy tags.

**Memory.** Each container has a memory and a PID cap, and every tmpfs a size
(`deploy/compose.yaml`: `tailscale` and `caddy` 256 MB and 128 PIDs, `xerscope`
`XERSCOPE_MEM_LIMIT` and 256 PIDs, `lexicon-init` `XERSCOPE_MEM_LIMIT` and 64 PIDs): past its cap the kernel kills that container alone, Docker restarts
it, and the host keeps its RAM. The app's cap is `XERSCOPE_MEM_LIMIT`, default `2g`. Measured
on a synthetic 43 MB export (97,121 activities): 0.95 GB at the peak of parsing, Streamlit's
cached copy included; a DCMA check on it, 0.9 GB on its own; each further file of that size
held in the session adds about 0.75 GB. A real export carries wider rows, so fewer
activities per MB: after loading the usual weeks, read the app's memory with `docker stats`
and keep the cap above it, within what the host can spare. If `docker compose up` says
`Your kernel does not support memory limit capabilities`, Docker dropped the cap. No container swaps, and
each has a CPU weight (`cpu_shares`), the app's below the sign-in's. No CPU quota is set.

**Files read at once.** On Done the app reads the chosen files on `XERSCOPE_LOAD_WORKERS`
processes (default `1` here). Each holds the export it reads, about 1 GB at the peak for 40 MB,
plus about 0.13 GB for its own Python, inside the same cap, while the app keeps the files already
read (0.75 GB each). At the end of a load the peak is about `weeks × 0.75 + workers × 1.1` GB for
exports of that size: 6 weeks on 2 workers, 6.7 GB, needs `XERSCOPE_MEM_LIMIT=8g`; the default
`2g` holds one file at a time and a couple of weeks. A file too large for the cap can stop the server, and
every session with it: with one worker (the default here), and for a file chosen alone, the files are read in the
server's own process from the start; with more, the files left are read there after a worker is killed for memory
(ADR-0017). Two workers read about 1.8 times faster than one. The app starts no more than one process per core. Raise both values together: 10 weeks on 4
workers, about 12 GB, needs `XERSCOPE_MEM_LIMIT=16g`. Then read the peak with `docker stats` as above,
and its `PIDS` column: the app is capped at 256, and the numeric libraries open a thread per core in each process.

## 8. Image on Docker Hub

Optional: a second registry, for a host that cannot reach `ghcr.io`. The session store's image is not one of the copies:
it comes from Docker Hub in every case, or from the mirror `XERSCOPE_SESSIONS_IMAGE` names.

1. hub.docker.com → create the repositories `xerscope`, `xerscope-caddy`, `xerscope-tailscale`,
   `xerscope-oauth2-proxy` and `xerscope-pocket-id` before the first run: a push to a missing repository
   creates it with the account's default visibility. Account settings → Personal access tokens: one
   **Read & Write** for GitHub.
2. GitHub → repository → Settings → Secrets and variables → Actions: secrets
   `DOCKERHUB_USERNAME` (`<docker-hub-login>`) and `DOCKERHUB_TOKEN` (the Read & Write one);
   variable `DOCKERHUB_IMAGE_OWNER` = `<docker-hub-login>`. Actions → `tests` → the latest run
   on main → Re-run all jobs; once it passes, its `publish` job pushes the images to both registries
   (`image.yml` publishes only a commit whose `tests` run passed).
3. `.env`: the five `XERSCOPE_*_IMAGE` lines with `<docker-hub-login>/` (`deploy/.env.example`), then
   `docker compose pull && docker compose up -d`. A private repository needs `docker login` on the host
   first, with a **Read-only** token.

Anyone holding the Read & Write token can push a `latest` the host would pull at the next update, so
pin a digest (§7).

## 9. Security checklist

- [ ] Nothing in the images but the programs (no data, no secret: `tests/test_docker.py` pins it); the packages are private and the host's token has `read:packages` only (§2).
- [ ] Tailscale key: tagged, single-use, non-ephemeral; once the node is up, delete it from the admin console and its line from `.env`, stack recreated (`TS_AUTH_ONCE`: it is never replayed, the node lives in the volume), and `docker inspect <tailscale-container> --format '{{.Config.Env}}'` shows no `tskey-auth-` value (§6).
- [ ] Tailscale container: userspace networking (`TS_USERSPACE`: no TUN device, no route, no DNS change on the host, no capability) and no diagnostic logs sent to Tailscale (`TS_NO_LOGS_NO_SUPPORT`).
- [ ] Tailnet policy: tagged nodes reach nothing (`grants` source `autogroup:member`, §3).
- [ ] App and Caddy images pinned by digest (`:1.0.0-rc.1@sha256:…`, §7), not by `latest`; the build verified with `gh attestation verify`; the Dockerfiles' base images are pinned the same way (`Dockerfile`, `deploy/caddy/Dockerfile`).
- [ ] Memory and PID caps on the ten containers, bounded tmpfs, read-only root filesystems; `docker compose up` prints no `does not support memory limit` (§7).
- [ ] `lexicon/` (§10): owned by the app's account, mode 700; read-only in the app; `generated/` written by `lexicon-init` only. `lexicon-init` is not started by `up` (profile `lexicon`, §10).
- [ ] The visitor cannot type a folder path nor upload an XER (`XERSCOPE_DATA_LOCKED`), sees no traceback (§5) and no Debug page (`XERSCOPE_DEBUG_PAGE` unset). `XERSCOPE_DEBUG_PAGE=1`
  in `.env`, stack recreated, puts the page back for a diagnosis: it shows whoever holds the URL how the app
  read every loaded file (block 12, the server's runtime, stays hidden on this stack); remove the line
  and recreate the stack after.
- [ ] Caddy answers every request, 404 and the redirect to sign in included, with `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, `Content-Security-Policy` (`default-src 'self'`: the browser loads scripts, styles, fonts and images from the app alone and connects to it alone, websocket included; `frame-ancestors 'self'`; `object-src 'none'`; `base-uri 'none'`), `Strict-Transport-Security` (with `includeSubDomains`) and `Permissions-Policy` (the CI job `deploy` runs the stack and checks them); no `Server` header; `Set-Cookie` gets `Secure`; `/_stcore/metrics` and `/_stcore/agent/*` answer 404 after the sign-in; downloads (`/media/*`) and the page itself (`/`, `index.html`) carry `Cache-Control: no-store`: the visitor's browser keeps the public JS chunks, never a download nor the HTML shell (the schedule data travels on the websocket and is never cached).
- [ ] Project folder readable by your account only (`.env`: keys in clear; `secrets/` and `pki/*.key` mode 600; `caddy-data/app` and `auth` owned by 65532, mode 700).
- [ ] On one machine, no `ports:` anywhere (on two, the checks of §13 done on the real host). `egress` network for the two tailscaled (and each Caddy, in their namespace, which reaches Let's Encrypt through it) only; `internal` (Caddy, oauth2-proxy, the app), `identity` (caddy-auth's node, oauth2-proxy, Pocket ID) and `sessions` (oauth2-proxy, its store) have no gateway: the app reaches nothing, the LAN does not reach it, and the public identity node cannot reach it either.
- [ ] Caddy: `admin off`, `default_bind 127.0.0.1`; a connection without tailscaled's PROXY protocol header is refused; the log keeps the visitor's IP (the one of that header) and the path, with the prefix replaced by `<prefix>` in the request line, Referer and redirect in the access log, and in the request line and Referer in the error log (global `log` block); it drops Streamlit's XSRF token and session id (WebSocket subprotocol) and the downloaded file's name (the tables export carries the project code).
- [ ] Caddy answers 403 to a sign-out started by another site and to a WebSocket whose Origin is not `https://<XERSCOPE_HOST>`; signing out clears the site's cookies and storage; more than 30 uploads in ten minutes get 429, a body over 2 MB gets 413.
- [ ] Caddy refuses with 429, before any sign-in work, a visitor over 300 requests a minute (on each node; per IPv4 address, per IPv6 /64; the CI job `deploy` checks both); the two Caddy containers run the `xerscope-caddy` image (§2 step 3: `list-modules` shows `rate_limit`).
- [ ] One account per reader, passkeys only (Pocket ID: user verification required, sign-ups off, no email code); `readers/emails.txt` lists exactly the `sub` of the readers of the day; sessions last 8 h at most and end after 30 min without action; `sh sessions.sh` was run once and sign-out ends a copy of the session cookie (ADR-0031).
- [ ] caddy-auth answers 404 to any request without its entry (`XERSCOPE_AUTH_PATH`) or the pass cookie the entry sets; the entry is masked in both Caddys' logs.
- [ ] caddy-auth answers 404 on the device flow, the sign-in from another device, PAR, introspection and the email code, 405 on a POST to `/authorize`, 400 on an authorization request without PKCE S256, 404 on the token endpoint; Pocket ID itself refuses PKCE `plain` or none and any refresh token (the CI job `deploy` checks them).
- [ ] The visitor's TLS ends in Caddy: `tailscale-serve.json` says `TCPForward`, never `HTTPS` or `TerminateTLS`; `/var/lib/tailscale/certs` holds no file (absent or empty) in either Tailscale container.
- [ ] Every hop inside the stack is TLS with the CA of `pki.sh`, valid for another month at least (`openssl x509 -enddate`).
- [ ] The logs reach the second machine, and the app's machine cannot open a session there (§12, its four checks).
- [ ] Review the logs now and then: Caddy's (one IP per reader, the paths you expect) and Pocket ID's audit log (Settings → Audit log: sign-ins, by reader, with IP and browser).

## 10. The Gantt "Ask" field

The Gantt & WBS page takes a sentence ("critical not started in civil works", "jalons en retard") and
offers, for each word, the filters it may mean in the schedule, each with the number of tasks it gives
(`analysis/query.py`, the grammar in `analysis/ask/`). The reader picks; the page then applies the
combination, one named step per filter. The words come from the file (WBS, activity codes, resources, task
names), from the company's trade words and from the files' variants. Nothing else runs: no model, no
container, no network access.

**The lexicon folder lives on the host only.** No lexicon file is in the repository or the
image (`tests/test_docker.py` checks every `.toml` packaged), none can be uploaded (the
standard upload refuses one, §5) and none can be downloaded from the app.
`XERSCOPE_LEXICON_DIR` (default `./lexicon`, in the project folder) holds two folders, created by hand,
owned by the `XERSCOPE_UID` account and readable by it only (Docker would create a missing
one owned by root, and the containers could not write it). Compose mounts it at `/lexicon` in both
containers, and the app and the CLI read it from `XERSCOPE_LEXICON` (`/lexicon` in the `xerscope`
service; unset, the Ask field reads no lexicon folder):

| Folder | Written by | Read by the Ask field | Holds |
|---|---|---|---|
| `generated/` | `lexicon-init` only, when you run it | `variants.toml` only, less the refusals | `variants.toml`: the exports' variants per source column, plurals and abbreviations (`analysis/ask/generated.py`); `report.txt`: groups per column, those new since the last run, and the section "to review (one letter apart, not used)": one pair per line with its column, never read by the Ask field |
| `curated/` | you, by hand; read-only in both containers | yes | `*.toml`: trade words (`[[group]] words = ["CVC", "HVAC"]`, which add to the built-in French-English words and come before them) and refusals of generated groups (`[[refuse]] column = "PROJWBS.wbs_name"`, `words = ["fondation", "fondations"]`: the generated group holding all those words is dropped; a refusal wins over `generated/`) |

Two words one letter apart are never read as one: on public XER files that rule joined
different words ("screed" / "screen", "coarse" / "course", "lighting" / "lightning") and
nothing in the files tells them from a typo ("gybsum" / "gypsum"). Read the "to review"
section of `report.txt` after a run and copy each true typo into a `curated/` file
(`[[group]] words = ["gybsum", "gypsum"]`).

After a change in `curated/`, run `docker compose restart xerscope`: the app reads it once per process, like
`generated/`. `xerscope lexicon /lexicon/curated` checks the curated files (a bad
file is named and the exit code is 1, never fatal to the app; Debug block 14, wherever the Debug page is on, lists the load errors,
each as its file and where it fails: line and column, byte (a file not saved as UTF-8), group or refusal number, a column that gives no words included; never the words it holds).

`lexicon-init` (`deploy/compose.yaml`) runs `xerscope lexicon build /data --out /lexicon`
with the app's image and account, no network (`network_mode: none`), a read-only root
filesystem, no capability, `no-new-privileges`, the exports read-only and the lexicon
read-only but for `generated/`, which must exist: without it the run stops
with `error: create <folder> owned by the app account, see docs/deploy.md §10` and exit
code 1 (it never creates one: Docker would make it root's). Files are replaced through a temporary file
and a rename, created 0600 (`mkstemp`); its log holds counts only.

Each export is checked before the generation and skipped if it fails, the others still read:
read without error (`unreadable`), its `%E` end line present (`incomplete`, a file still being
copied), the tables `TASK` and `PROJWBS` present (`missing table TASK`, `missing table
PROJWBS`), a project to select (`no project`), at most 64 MB (`too large`: a 40 MB export
peaks at about 1 GB parsed, §7, and the default memory cap is 2 GB; `LEXICON_MAX_BYTES` in
`cli/lexicon.py`). The exports are read one at a time and only their words kept, so the peak is the
largest export's, whatever their number. `report.txt` ends with a section `skipped (not read):`, one `<file>: <reason>` per
line; the log says `<n> file(s) skipped, named in generated/report.txt` and never names an
export (their names are often the project's), nor quotes one. When no export passes (or the
folder holds none), `generated/` is left as it is, the log says `error: no valid XER file in
the source folder (<n> skipped), generated/ left as it is` and the exit code is 1.

**When to run it.** `lexicon-init` is in the compose profile `lexicon`: `docker compose up`
leaves it out, and the app never waits for it. The app starts
with the `generated/` the last run left (none before the first run: the Ask field then reads
`curated/` and the variants it derives in memory from the loaded files). Run it after new
exports have landed, or before reviewing `report.txt`, from the project folder (a curated
refusal needs no run: `generated/` is written unfiltered and the app drops the refused groups
when it reads it, so a restart of the app is enough):

```
docker compose run --rm lexicon-init
```

Compose enables the profile of a service named on the command line by itself (Docker docs,
"Using profiles with Compose"). The output is one line per column
(`<column>: <n> group(s), <k> new`), a total (`<n> group(s) from <k> file(s) written, <m> new`),
the skipped line if any, exit code 0. The app reads `generated/` and `curated/` (trade words and refusals) once per process:
`docker compose restart xerscope` to use the new files.

The web page writes nothing in this folder: the app's mount is read-only, and no word a visitor types is
kept past the session ([ADR-0042](adr/0042-ask-proposes-filters-the-reader-picks.md)).

A language model was measured against this and not kept (its measurement client has since
been removed): understanding the sentence,
Qwen3.5-2B Q4 reached 55 % of the held-out sentences against the grammar's 100 %, in
about 19 s a sentence on a 4-core x86; summarising an answer from
computed values, 17 of 20 summaries passed a value check and about a third of those
misused a value when read. The backlog says what would change that measurement.

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `docker compose pull`: `unauthorized` / `pull access denied` on ghcr | the account is not logged in to ghcr.io, or its token has expired | log in (§2 step 2) |
| `manifest unknown` | tag typo; owner must be lowercase `xerscope` | check the `publish` job of that tag's `tests` run |
| tailscale log `permission denied` `/var/lib/tailscale`, then `state "NoState", waiting` in a loop | the state is a host folder (an older compose): root without capabilities cannot write there | use the named volume of `deploy/compose.yaml` |
| `funnel: not permitted` | ACL `nodeAttrs` missing or key not tagged | fix ACL, new tagged key, a new `xerscope_tailscale-state` volume (§7) |
| `Serve config loaded` absent | `tailscale-serve.json` not mounted or invalid JSON | check the name in the project folder; validate the JSON |
| 404 on the full URL | URL ≠ `XERSCOPE_PATH`, or a slash inside the variable | value without slashes, URL `/<random>/` (`/<random>` alone redirects there) |
| 502, Caddy log `dial tcp <ip>:8501: connection refused` with the app *Healthy* | Caddy resolves `xerscope` to the tailscale container (its hostname, in the `/etc/hosts` of the namespace Caddy shares) | upstream `app:8501`, the app's network alias, as in `deploy/` (check: `docker compose exec caddy getent hosts app`) |
| 502 | app not healthy yet, or `/data` unreadable | wait 40 s; xerscope log; §5 |
| caddy or caddy-auth restarts, log `exec /usr/bin/caddy: operation not permitted` | an `xerscope-caddy` image older than this `compose.yaml`: its binary carries a file capability the compose file no longer allows | update the Caddy image (§7) |
| caddy or caddy-auth restarts, log `permission denied` on `/etc/caddy/Caddyfile` or `/pki/ca.crt` | the file is not readable by uid 65532, the account Caddy runs as | `chmod 644 Caddyfile Caddyfile.auth pki/ca.crt` (§4), recreate the stack |
| "Sign in again: No reader is signed in" after a good passkey, app log `ID token not accepted: no usable key of the issuer` | `issuer-keys` did not copy Pocket ID's public keys | `docker compose logs issuer-keys` gives the reason; then `docker compose up -d issuer-keys` |
| the same, app log `signed with a key the issuer's file does not hold` | Pocket ID's key was rotated since the last start | `docker compose up -d issuer-keys`, then sign in again |
| the same, app log `XERSCOPE_ISSUER or XERSCOPE_OIDC_CLIENT_ID is not set` | a new image with an older `compose.yaml` | copy `compose.yaml` and `issuer_keys.py` from `deploy/` again (§7), recreate the stack |
| a plain "Sign in again" page (403) on a reload | the app ended this sign-in (idle, 8 h, "My sessions", restart) while oauth2-proxy's cookie was still good | its "Sign in" link |
| 403 from oauth2-proxy after the passkey, or sign-in loops back to Pocket ID | the reader's `sub` is not in `readers/emails.txt` (an email there counts for nothing), or a comma somewhere in the file stopped oauth2-proxy from reloading it | add the account's `sub` (§3); the app's log names the wrong lines |
| 502 on every page, caddy log `x509: certificate signed by unknown authority` or `certificate has expired` | `pki/` from another run of `pki.sh`, or expired | `sh pki.sh <app-uid>`, recreate the stack (§3) |
| the browser shows a TLS error, caddy log `could not get certificate` | Let's Encrypt did not reach the name (Funnel off for the tag, name not yet in DNS), or its limit of 5 a week is reached | read the reason in that line; Caddy tries again by itself |
| the stack does not start: `bind source path does not exist: .../caddy-data/app` | the folder was not created | §3, "Their folders" |
| caddy log `permission denied` under `/data/caddy` | the folder is not owned by 65532 | `chown 65532 caddy-data/app caddy-data/auth`, recreate the stack |
| Pocket ID: `invalid redirect URI` | the client's callback URL differs from `https://<XERSCOPE_HOST>/<XERSCOPE_PATH>/oauth2/callback` | correct it in Pocket ID → OIDC clients |
| the page stays blank, Caddy log `_stcore/stream` with `"status": 403` | `XERSCOPE_HOST` is not the name in the address bar: the WebSocket's Origin is compared with it | the node's name without `https://` or a slash, in lower case, in `.env`; recreate the stack |
| 429, Caddy log `"status": 429` | over 300 requests a minute from one address (a crawler, a retry loop, or many people behind one company proxy; one first visit is ~125) | wait a minute; if it is real use, raise `events` in `deploy/Caddyfile`, recreate the stack |
| caddy log `unrecognized directive: rate_limit` | the stock `caddy` image runs instead of `xerscope-caddy` | `compose.yaml` and `.env` (`XERSCOPE_CADDY_IMAGE`) as in `deploy/` |
| caddy or caddy-auth restarts, log `unrecognized config adapter` | an `xerscope-caddy` image older than this `compose.yaml` | update the Caddy image (§7) |
| one reader gets `ERR_SSL_VERSION_OR_CIPHER_MISMATCH`, `ERR_SSL_PROTOCOL_ERROR` or a like message, the others do not | a browser or a company proxy without TLS 1.3 | §7, "What a reader needs" |
| app lists no file | `XERSCOPE_EXPORTS` path/case, or permission | §5 |
| the app container restarts while files load (`docker compose ps`: a recent start) | the memory cap: the kernel killed it | load fewer weeks at once, or raise `XERSCOPE_MEM_LIMIT` in `.env` within the host's free RAM (§7), recreate the stack |
| old node still listed in the admin console, the new one named `xerscope-1` or `xerscope-auth-1` | state volume deleted, the node started again before the old machine was removed | remove the stale machine there; then, on the new one, **Edit machine name**: uncheck **Auto-generate from OS hostname** and give `xerscope` (the identity node: `xerscope-auth`) |

## 12. The logs machine

The logs go to a second machine, which the app's cannot read or change (ADR-0045): on Proxmox, an unprivileged
container (LXC) with 512 MB of memory and 10 GB of disk, in the internal zone, while the app's virtual machine is
in the exposed one. Both run Debian or Ubuntu. Every command is run as root.

**On the logs machine:**

```bash
apt install rsyslog rsyslog-relp postfix     # postfix: "Satellite system", your mail provider as relay
sh certs.sh                                  # deploy/logs/certs.sh: writes log-pki/, once a year
install -d -m 750 /etc/rsyslog.d/xerscope
install -m 640 log-pki/logs/* /etc/rsyslog.d/xerscope/
cp receive.conf /etc/rsyslog.d/90-xerscope-receive.conf      # first: your two mail addresses in it
cp retention.conf /etc/tmpfiles.d/xerscope-logs.conf
```

On Ubuntu, rsyslog runs as `syslog`: `chgrp -R syslog /etc/rsyslog.d/xerscope` too. Copy `log-pki/app/` to the
app's machine, delete `log-pki/`, then `systemctl restart rsyslog`.

Firewall, on the router between the two zones and again on this machine (Proxmox: the container → Firewall): in
from the app's machine, TCP 6514 only, the one opening from the exposed zone to the internal one; SSH from your own
computer only, never from the app's machine. No account and no key of the app's machine on this one.

**On the app's machine:**

```bash
apt install rsyslog rsyslog-relp
install -d -m 750 /etc/rsyslog.d/xerscope
install -m 640 app/* /etc/rsyslog.d/xerscope/                # the folder copied above; then delete it
cp logs/send.conf /etc/rsyslog.d/90-xerscope-send.conf       # first: the logs machine's address in it
```

`/etc/docker/daemon.json`, so that the containers write to the journal, each line under its container's name:

```json
{ "log-driver": "journald", "log-opts": { "tag": "{{.Name}}" } }
```

Then `systemctl restart docker rsyslog` and recreate the stack: a container keeps the driver it was created with.
`docker compose logs` still answers.

**Check it, once both run:**

1. `logger hello` on the app's machine: the line is in today's file of `/var/log/xerscope/` on the logs one. Open
   the app: lines of `xerscope-caddy-1` follow. If `hello` is missing, read `journalctl -u rsyslog` on both; if
   that is silent, `ForwardToSyslog=yes` is missing from `/etc/systemd/journald.conf` on the app's machine.
2. Stop the logs machine for 10 minutes, run `logger during` meanwhile, start it: the line arrives within a minute.
3. Try to sign in five times with a passkey this Pocket ID does not know: one mail arrives.
4. From the app's machine, `ssh <logs-address>` gets no answer.

Put this machine in the encrypted backup: without it, the logs are lost with the computer.

### The daily check of the certificates

`logs/certificates.py` (ADR-0046) runs once a day on the app's machine and writes one line to syslog, which the lines
above carry to the logs machine: `ok`, `problem` (a certificate missing or near its end, or Certificate Transparency
shows one for a public name whose key this stack never held) or `could not look` (the question could not be asked or
its answer not trusted). It reads certificates, never a key. It needs `python3` and `openssl`, and a way out to
`api.certspotter.com` over HTTPS.

On the app's machine, as root, with your two names (`XERSCOPE_HOST` and `XERSCOPE_AUTH_HOST` of `.env`):

```bash
install -o root -g root -m 755 logs/certificates.py /usr/local/sbin/xerscope-certificates
echo '23 5 * * * root /usr/local/sbin/xerscope-certificates /opt/xerscope xerscope.<tailnet>.ts.net xerscope-auth.<tailnet>.ts.net >/dev/null' \
  > /etc/cron.d/xerscope-certificates
/usr/local/sbin/xerscope-certificates /opt/xerscope xerscope.<tailnet>.ts.net xerscope-auth.<tailnet>.ts.net
```

The last line runs it once and prints what it logs. On the first run it may report certificates that are yours: those
tailscaled obtained before the move to Caddy, or Caddy's earlier ones, until they expire. Check each in the search
(its key, its names, its end), then accept it: add its key, the 64 characters of the line, to `caddy-data/known-keys`.
Any other one was not asked for by this stack: treat the node key as taken (docs/security.md, Keys and secrets).

Cert Spotter answers without an account "for personal or evaluation purposes"
([its API](https://sslmate.com/help/reference/ct_search_api_v1)); an organisation takes the free account and puts its
API key in `caddy-data/certspotter-token` (`chmod 600`).

On the logs machine, the same day:

```bash
install -o root -g root -m 755 silence.sh /usr/local/sbin/xerscope-silence       # deploy/logs/silence.sh
echo '41 7 * * * root /usr/local/sbin/xerscope-silence <admin@example.com>' > /etc/cron.d/xerscope-silence
```

`receive.conf` mails on `problem` and on `could not look`, once a day at most; `xerscope-silence` mails on the third day
without an `ok`, whether the check no longer runs, cannot look, or the logs stopped arriving. Neither mail names a reader or the public names.

Check it: the line of the run above is in `/var/log/xerscope/` on the logs machine; there,
`/usr/local/sbin/xerscope-silence <admin@example.com>` sends nothing, and `LOGS=/nowhere` before it sends the mail.

## 13. Two virtual machines

Optional ([ADR-0048](adr/0048-the-relay-and-the-services-on-two-machines.md)): what the Internet reaches on one virtual
machine, everything it protects on another, the firewall between them. One machine stays the default, and the sections above
hold for both layouts but for what follows. What this closes, and what stays open: [security.md](security.md), "One
physical machine".

| | The relay | The services machine |
|---|---|---|
| `COMPOSE_FILE` in `.env` | `compose.relay.yaml` | `compose.services.yaml` |
| Runs | Tailscale and Caddy, twice | the app, oauth2-proxy, its session store, Pocket ID, `issuer-keys`, `lexicon-init` |
| Holds | the two Tailscale nodes, `caddy-data/`, `pki/ca.crt` | `secrets/`, `readers/`, `pocket-id-data/`, `pki/`, `lexicon/`, the exports |
| Publishes | nothing | 8501 (the app), 4443 (oauth2-proxy), 1411 (Pocket ID), on its own address |

### The zones and the firewall

- Each machine is in a zone of its own: a virtual switch, or a VLAN up to the firewall, and one network card per machine. Two
  subnets on one switch are not two zones: the machines would talk without the firewall.
- The firewall is the only machine in both zones. The hypervisor has no address in either, routes nothing between them, and
  shares no folder, disk or clipboard with them; its administration is on a network neither reaches.
- Both machines have a fixed address: the rules, Docker's published ports and what the services believe rest on it.

The firewall lets these flows pass and refuses the rest, IPv6 included, with a line in its log:

| From | To | Port |
|---|---|---|
| `<relay-address>` | `<services-address>` | TCP 8501, 4443, 1411 |
| `<relay-address>` | the Internet, never a private address | TCP 443: Tailscale, Let's Encrypt, the images, Cert Spotter |
| `<relay-address>` | the firewall, as DNS and time server | 53; UDP 123 |
| `<services-address>` | the firewall, as time server | UDP 123 |
| `<relay-address>`, `<services-address>` | `<logs-address>` (§12) | TCP 6514 |
| `<admin-address>` | the two machines, the logs machine | TCP 22 |
| `<services-address>` | the Internet, and the firewall's DNS | TCP 80 and 443; 53: opened by hand for an update, then closed |
| `<relay-address>` | the Internet | TCP 80, if its system's updates need it: the same |

Name the services machine by its address, never "any" nor its whole zone: its containers leave with addresses of their own
(172.x), so the rule opened for an update does not let them out. Tailscale asks for TCP 443 to any address; UDP makes it
faster and is optional ([its firewall page](https://tailscale.com/kb/1082/firewall-ports)).

On the two machines, a local firewall too: refuse what comes in, but SSH from your computer.

```bash
ufw default deny incoming && ufw allow from <admin-address> to any port 22 proto tcp && ufw enable
```

On the services machine this also keeps the containers from the machine's own programs, SSH first: no other rule does. It does not
filter the three ports: what Docker publishes bypasses `ufw`
([Docker's page](https://docs.docker.com/engine/network/packet-filtering-firewalls/#docker-and-ufw)). The firewall between
the machines does.

### The files

Both machines get the project folder of §4, and the same `.env` (§6) but for these lines:

```
COMPOSE_FILE=compose.relay.yaml              # compose.services.yaml on the services machine
XERSCOPE_SERVICES_ADDRESS=<services-address>
XERSCOPE_RELAY_ADDRESS=<relay-address>       # the one address the services believe about a visitor
```

`TS_AUTHKEY` and `TS_AUTHKEY_AUTH` go into the relay's alone. Then `docker compose config --quiet` on each prints nothing.

1. On the services machine, §3 except `caddy-data/`: `pki.sh`, the secrets, the readers, Pocket ID's folder.
2. On the relay, `caddy-data/app` and `caddy-data/auth` (§3), and `pki/ca.crt` copied from the services machine
   (`chmod 644`): this file only, it is public. Never a `.key`, `secrets/` nor `readers/`.
3. Start the services, then the relay (§6).

What changes in the life of the stack:

| When | Do |
|---|---|
| Once a year, `pki.sh` (§7) | on the services machine, then copy the new `pki/ca.crt` to the relay and recreate the stack on both: until then every page answers 502 |
| An update (§7) | Caddy's and Tailscale's images on the relay, the others on the services machine: there, open the rule for updates, `docker compose pull`, close it, `docker compose up -d` |
| The logs (§12) | on the logs machine `sh certs.sh relay` instead of `sh certs.sh`: `log-pki/app/` goes to the services machine, `log-pki/relay/` to the relay. The rest of §12 on both |
| The daily check of the certificates (§12) | on the relay alone: the public certificates are there, and `pki/ca.crt` ends the same day as the others. The mail of the third day then says that the relay went silent; nothing says it of the services machine |

### Check it on the real host

CI proves that the services have no way out on one machine; it cannot prove your firewall. Do this before any secret is copied,
and again after a change of the hypervisor's network or of the firewall. On the relay, as root:

| Command | Expected |
|---|---|
| `arping -c 3 -I <card> <firewall-address>` | answers: the test works |
| `arping -c 3 -I <card> <services-address>` | no answer: no common network |
| `ip route get <services-address>` | `via <firewall-address>` |
| `ping -6 -c 3 ff02::1%<card>` | the relay and the firewall at most |

The same four on the services machine, with the relay's address. Then, once the services run:

1. From the relay, `curl -sS --max-time 5 https://<services-address>:8501/` ends on a certificate error: the app answers.
2. **Turn off the firewall's rule for the three ports** and clear its states. The same command must end on a timeout: the app
   must become unreachable. If it still answers, the traffic does not cross the firewall and the two machines protect
   nothing: stop there. Turn the rule on again.
3. From the relay, `curl -sS --max-time 5 telnet://<services-address>:22` ends without an answer, with a line in the firewall's log.
4. With the rule for updates open, on the services machine:

   ```bash
   call() { docker compose exec xerscope /app/.venv/bin/python -c "import socket; socket.create_connection(('$1', $2), 5)"; }
   call <outside-address> 443                # an error: no way out
   call <services-address> 22                # an error: ufw keeps the machine's own SSH from the containers
   call oauth2 4443                          # nothing printed: the command works
   ```

5. The visit: sign in, open a page, sign out. The firewall's log holds no refusal of the relay towards the services.

### Moving from one machine to two, and back

Two new machines, the old one stopped and kept: nothing to undo if it goes wrong. The names, the addresses readers use and
their passkeys do not change; the site is closed meanwhile.

1. Build both machines, the zones and the rules; do the first checks above.
2. On both, the project folder and `.env`; no Tailscale key. `docker compose pull`. On the services machine: `sh pki.sh <app-uid>`,
   a new `secrets/cookie_secret`, `sh sessions.sh` (§3). On the relay: `pki/ca.crt`, and `caddy-data/app` and `caddy-data/auth`, empty.
3. On the relay, `docker compose create`: it makes the two Tailscale volumes, empty, and starts nothing.
4. On the old machine, `docker compose down`, and leave it down: **never run both**, they are the same two Tailscale nodes.
5. Copy from the old one, as root, owners and modes kept (`rsync -a --numeric-ids`), through your computer:
   - to the services machine: `readers/`, `pocket-id-data/`, `lexicon/`, the exports, `secrets/idp_encryption_key`,
     `secrets/oidc_client_secret`;
   - to the relay: `caddy-data/` (Let's Encrypt gives 5 certificates a week), and the content of the volumes
     `xerscope_tailscale-state` and `xerscope_tailscale-auth-state`: the folder that
     `docker volume inspect <volume> --format '{{.Mountpoint}}'` gives on each machine.
6. Start the services, then the relay. Do the checks above, then those of §12: a line of each machine in the logs.
7. After a week, destroy the old machine's disk: it holds every secret of both.

**Back**, while the old machine is kept: `docker compose down` on both, then start the old one, as it was. An account, a passkey or a
reader added since is lost, unless `pocket-id-data/` and `readers/` are copied back first. Later: one machine again is `compose.yaml` on the services
machine (`COMPOSE_FILE` removed), with the relay's `caddy-data/`, volumes and flows, and the relay stopped.
