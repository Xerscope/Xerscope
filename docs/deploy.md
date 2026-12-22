# Deployment guide: Synology DS918+, DSM 7.4, Container Manager (Projects)

Target: a few readers outside the home network, on laptops that can install nothing, reach
`https://xerscope.<tailnet>.ts.net/<random>/`, each signing in with their own passkey
(ADR-0031). The NAS publishes no port; everything goes out through Tailscale Funnel.

```
GitHub Actions ──push──▶ ghcr.io/xerscope/xerscope:<tag>, xerscope-caddy:<tag>, xerscope-tailscale:<tag>, xerscope-oauth2-proxy:<tag>, xerscope-pocket-id:<tag> (public, no login)
                                   │ pull (Container Manager > Project)
      ┌──────────────────── project "xerscope" on the DS918+ ─────────────────────┐
      │ tailscale (Funnel) ◀── https ── reader's browser ── https ──▶ tailscale-auth │
      │   └─ caddy 127.0.0.1:8080 (rate_limit, forward_auth)     caddy-auth ─┘      │
      │        ├─ TLS ─▶ oauth2-proxy (session, readers file) ─ TLS ─▶ pocket-id    │
      │        └─ TLS ─▶ xerscope ─ /volume1/<shared-folder>:ro      (passkeys)     │
      └───────────────────────────────────────────────────────────────────────────┘
```

Seven containers. Tailscale runs twice (the app's node and the identity
node). The five images are built here by
`.github/workflows/image.yml` (the last job, `publish`, of the `tests` workflow): the app, Caddy with the `rate_limit` module
(`deploy/caddy/Dockerfile`; the stock caddy image has no such module and the NAS cannot
build), and Tailscale, oauth2-proxy and Pocket ID, each its pinned release with the binaries compiled
again on a Go and a golang.org/x/net that carry the fixes the release lacks (`deploy/<name>/Dockerfile`). Each build is tagged `latest` (main), `sha-<short>` (its commit) and, from a git tag
`v1.0.0-rc.1`, `1.0.0-rc.1`; `latest` is the compose default for the first start, the NAS then runs a
release tag or a digest (§7). A fourth, `lexicon-init`, runs the app's image on demand only,
then exits: `up` and Build leave it out (§10). Container Manager with Projects (DSM 7.2+) is
required: the stack is a compose file.

## 1. What DSM 7.4 changes

| DSM ≤ 7.1, package *Docker* | DSM 7.2+, package *Container Manager* |
|---|---|
| no Compose UI → one hand-made all-in-one container (tailscaled + Caddy + Streamlit under a supervisor) | **Project** = a docker-compose stack from a folder → `deploy/compose.yaml`: Tailscale's official image, the app and `xerscope-caddy` pulled from ghcr |
| registry login form only; `ghcr.io` rejected ("returned bad result") | a **public** ghcr package needs no login: Compose pulls `ghcr.io/xerscope/xerscope:latest` directly |
| env vars typed in the container form (key, prefix, hash) | a **`.env`** file next to `compose.yaml` (keys, names, prefix, client id, exports folder), read by Compose for its `${...}` interpolation; `secrets/`, `pki/` and `readers/` next to it (§3) |
| node state in a host folder | node state in the Docker named volume `tailscale-state` (`/var/lib/tailscale`): a new node with a new key, nothing moved (§6) |

Caddy and Tailscale are now updated independently of the app (Dependabot bumps the
pinned releases in `deploy/<name>/Dockerfile`), and the app container runs read-only, non-root, on an internal network with
no route to the internet.

## 2. Pre-flight (from your PC, once)

1. **Image published.** GitHub → Actions → `tests` → last run on `main` green, its `publish`
   jobs (`image.yml`, one per image) included. Package list: `github.com/orgs/Xerscope/packages`.
2. **Packages public.** Packages `xerscope`, `xerscope-caddy`, `xerscope-tailscale`, `xerscope-oauth2-proxy` and `xerscope-pocket-id` → Package settings → Danger
   zone → visibility **Public**. A public image pulls anonymously; the repository is public, the image adds
   nothing to what is already readable. (A private package would need a classic PAT
   `read:packages`, and Container Manager cannot log in to `ghcr.io` — use the Docker Hub
   mirror instead, §8.)
3. **Pull it somewhere that is not the CI.**

   ```bash
   docker pull ghcr.io/xerscope/xerscope:latest
   docker run --rm ghcr.io/xerscope/xerscope:latest --help          # distroless: no shell, only the CLI
   docker inspect ghcr.io/xerscope/xerscope:latest \
     --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'   # = commit sha
   docker run --rm ghcr.io/xerscope/xerscope-caddy:latest caddy list-modules | grep rate_limit
   ```

   The DS918+ is x86-64: `linux/amd64` only, which is what the workflow builds.

## 3. Secrets, sign-in and readers

Nothing below is a password: readers sign in with a passkey (a key on their laptop or phone,
unlocked by its PIN or fingerprint), held by Pocket ID; oauth2-proxy keeps their session; Caddy
asks oauth2-proxy on every request (ADR-0031).

**Internal CA**, once a year, as root on the NAS (SSH), in `docker/xerscope/`:

```bash
sh pki.sh <app-uid>     # XERSCOPE_UID, 65532 by default: writes pki/, the CA key deleted at the end
```

Every hop inside the stack is TLS and trusts this CA only. `openssl x509 -enddate -noout -in
pki/app.crt` gives the expiry; before it, run the script again and Build.

**Three random values**, files in `secrets/` (never in `.env`: `docker inspect` prints variables):

```bash
mkdir -p secrets && cd secrets
openssl rand 32 > cookie_secret        # 32 raw bytes, no newline: oauth2-proxy's AES key (16, 24 or 32 bytes, read as is)
openssl rand -base64 32 > idp_encryption_key                  # Pocket ID encrypts its keys with it
touch oidc_client_secret                                      # filled at step 3 of "First start" below
chown 65532 * && chmod 600 *
```

**Readers**: `readers/emails.txt`, one email per line. oauth2-proxy rereads it when it changes and
checks it on every request; the app checks it at every click. Removing a line locks that reader
out at once, open pages included (ASVS 7.4.2).

**Pocket ID's data**: `mkdir pocket-id-data && chown 65532 pocket-id-data && chmod 700
pocket-id-data`. It holds the accounts and passkeys: back it up (Hyper Backup, encrypted); lost,
every reader enrols again.

**Without SSH (DSM only).** The CA, the secrets and the data folder in one root task, run again
once a year for the certificates: Control Panel → Task Scheduler → Create → Scheduled Task →
User-defined script, user **root**, unticked "Enabled" (it runs only when you press Run), script
(`<app-uid>` = `XERSCOPE_UID`, 65532 by default):

```bash
cd /volume1/docker/xerscope || exit 1
{
  sh pki.sh <app-uid>
  mkdir -p secrets readers pocket-id-data
  [ -s secrets/cookie_secret ] || openssl rand 32 > secrets/cookie_secret
  [ -s secrets/idp_encryption_key ] || openssl rand -base64 32 > secrets/idp_encryption_key
  [ -e secrets/oidc_client_secret ] || printf pending > secrets/oidc_client_secret
  chown 65532 secrets/* pocket-id-data
  chmod 600 secrets/*
  chmod 700 pocket-id-data
  ls -ln pki secrets
} > setup.log 2>&1
```

Run it, then read `setup.log` in File Station: `pki/: CA and three certificates`, seven files in
`pki/`, three in `secrets/`. The `[ -s … ] ||` guards keep an existing secret: a new
`idp_encryption_key` would leave Pocket ID unable to read its own data. Files copied from GitHub
keep Unix line endings when saved from the **Raw** view; `$'\r': command not found` in the log
means Windows ones. The client secret (step 3 below) goes in by a second root task of one line,
deleted once run (its script holds the secret). `.env` and `readers/emails.txt` are edited with
the Text Editor package (show hidden files in File Station for `.env`).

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

1. Build (§6) with `readers/emails.txt` holding your own email and
   `XERSCOPE_OIDC_CLIENT_ID=pending` (the client exists only after step 3; oauth2-proxy starts
   with the placeholder). Open `https://xerscope-auth.<tailnet>.ts.net/<random-2>/setup` at once,
   on your phone, and register your admin passkey (the first account is the admin; do it before
   anyone else could). `/setup` exists only while there is no account: an account created without
   its passkey is started again by stopping the project, emptying `pocket-id-data/` and building.
   `/setup` leaves the admin's email **unverified**: Users → your account → "Mark as verified"
   (the button must then read "Mark as unverified"), or oauth2-proxy answers 403 after the
   passkey ("email … isn't verified" in its log).
2. Pocket ID → Settings → API keys → create one, expiring in a day, for the steps below.
3. OIDC clients → Add: name `xerscope`; callback URL exactly
   `https://xerscope.<tailnet>.ts.net/<random>/oauth2/callback`; **PKCE on**; public client off;
   "Requires reauthentication" on; refresh token lifetime **1 minute**, access token lifetime
   **15 minutes** (oauth2-proxy never refreshes: the 8 h session is its own cookie). Under
   "Allowed user groups", a group `xerscope-readers` you are a member of (User Groups → Add):
   Pocket ID then refuses anyone outside it ("You are not allowed to access this service"), a
   second list beside `readers/emails.txt`. Copy the
   client id into `.env` (`XERSCOPE_OIDC_CLIENT_ID`) and the secret into `secrets/oidc_client_secret`
   without a newline (oauth2-proxy reads the file as is: `echo` would add one to the secret),
   then Build:

   ```bash
   printf '%s' '<secret>' > secrets/oidc_client_secret && chown 65532 secrets/oidc_client_secret && chmod 600 secrets/oidc_client_secret
   ```

**Enrol a reader** (no email anywhere: ASVS 6.3.6):

1. Pocket ID → Users → Add (their email, the one of `readers/emails.txt`, **required** although
   Pocket ID v2 makes it optional: without it the ID token has no email and oauth2-proxy fails the
   callback, "neither the id_token nor the profileURL set an email"; left **verified**: the
   button must read "Mark as unverified"; oauth2-proxy refuses an unverified email), then add them to the group
   `xerscope-readers`; add the email to `readers/emails.txt`.
2. Call the reader to confirm it is them, then create a one-time login code of **20 minutes**
   (the admin page's shortest choice is one hour; the API takes any duration). Not 15 minutes or
   less: Pocket ID v2.19.3 then makes a 6-character code (`onetimeaccess/service.go`), and with
   sign-in by email off its code page waits for 12 characters, so "Submit" stays greyed and the
   link does nothing, without an error. A 20-minute code has 12 characters:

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
   admin account: `docker compose exec pocket-id /app/pocket-id one-time-access-token <you>`, or
   without SSH a root task `docker exec xerscope-pocket-id-1 /app/pocket-id one-time-access-token
   <you> > /volume1/docker/xerscope/token.log 2>&1`; open the link it prints with
   `/<random-2>` in front of `/lc/`, then delete `token.log`.

**Remove a reader**: delete their line in `readers/emails.txt` (effective at once), then disable
the account in Pocket ID.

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
- Settings → Keys → Generate auth key, twice (`TS_AUTHKEY` and `TS_AUTHKEY_AUTH`, one per
  node): **Reusable: no, Ephemeral: no, Pre-authorized: yes, Tags: `tag:xerscope`**.
  Non-ephemeral so the nodes (and their URLs) survive restarts; the identity node's name is
  final, since passkeys are bound to it.
- DNS → MagicDNS and HTTPS certificates **on**.

A key or a prefix pasted anywhere else than the NAS (chat, ticket, screenshot) is burned:
revoke the key, change the prefix.

## 4. Files on the NAS

File Station → `docker/xerscope/` (`/volume1/docker/xerscope/`) = a copy of the `deploy/`
folder of the repository:

| On the NAS | Edit |
|---|---|
| `compose.yaml` | nothing |
| `Caddyfile`, `Caddyfile.auth` | nothing (the prefix comes from the environment); readable by everyone (`chmod 644`, like `pki/ca.crt`): Caddy runs as uid 65532 |
| `pki.sh` | nothing: run once a year (§3); `pki/` is what it writes |
| `secrets/`, `readers/`, `pocket-id-data/` | create them (§3) |
| `tailscale-serve.json` | nothing |
| `caddy/` | not used on the NAS: the Caddy image is pulled (`xerscope-caddy`), never built there |
| `.env.example` | nothing: the template of `.env` (§6) |
| `tailscale/` | not used on the NAS: the Tailscale image is pulled (`xerscope-tailscale`), never built there |
| `oauth2-proxy/`, `pocket-id/` | not used on the NAS: their images are pulled (`xerscope-oauth2-proxy`, `xerscope-pocket-id`), never built there |
| `lexicon/` | create it with `generated/`, `curated/` and `suggested/` in it, owned by the app's account (§10) |

Add a `.env` from `.env.example` (§6). Container Manager's Environment fields at project
creation do not feed the compose file's `${...}` interpolation: left empty, the build stops with
`required variable XERSCOPE_PATH is missing a value: secret URL prefix` (the same, each with its
own message, for `XERSCOPE_AUTH_PATH`, `XERSCOPE_HOST`, `XERSCOPE_AUTH_HOST` and
`XERSCOPE_OIDC_CLIENT_ID`).
`docker` is a shared folder: restrict it to your DSM account (Control Panel → Shared
Folder → Permissions). DSM stores the project's variables in clear too, readable by any
DSM administrator — same confidentiality as the folder, not a vault.

## 5. The exports folder

A shared folder (for example `planning`), weekly `.xer` dropped by Synology Drive or
SMB; sub-folders are not read. Mounted read-only: the app cannot alter or delete anything.
On the NAS the app runs as a dedicated DSM account, the only one besides yours that can read
the folder; *Everyone* would open the exports to every NAS account. Create the account
(Control Panel → User: group `users`, every application denied, no access to any other
shared folder), give it read-only on a shared folder that holds only the exports to show
(for example `xerscope-data`: hidden, no recycle bin, not encrypted, since an encrypted
folder is not mounted at boot), and read its uid with a Task Scheduler script run as your
own account: `id <account> > /volume1/docker/xerscope/uid.txt 2>&1`. Then
`XERSCOPE_UID` and `XERSCOPE_GID` in `.env`. Without them the app runs as uid 65532, which
has no right on that folder: the page shows no file and the log says `Permission denied`.

The case of the folder name matters inside the container: `/volume1/Planning` and
`/volume1/planning` are two different paths. Copy it from File Station.

A standard of your own (a `.toml`, docs/standards.md "Your own standard") goes in the same
folder: `XERSCOPE_STANDARDS` points at it, the XER reader keeps the `.xer` files only and the
standards loader the `.toml` files only. It is read at each start and listed on the Schedule
health, Audit and Overview pages for every visitor; a wrong file is reported under the standard
picker, the exports still load.

A baseline other than an update's own comes from the same folder: one of its updates, a P6 XML
export placed there, or the file `XERSCOPE_BASELINE` names (commented out in `deploy/compose.yaml`).

The visitor reads this folder and nothing else: `XERSCOPE_DATA_LOCKED` removes the files
window's field that takes a path and the XER uploads (exports and baseline: one parsed 40 MB export
takes about 1 GB, so a few uploads would exhaust the app's memory cap, §7). New weeks go in
the shared folder. The uploads left are small files held in the session only, each capped at
1 MB (`STREAMLIT_SERVER_MAX_UPLOAD_SIZE`): on the Schedule health page a standard (.toml) and the
counts of a P6 Check Schedule report (.csv), and on the Debug page, when it is on (§9), a P6
Activities export (.csv); on the Site items page a Dalux list export (.xlsx) and its column file (.toml); on
the Report page a layout (.toml). A Dalux export over 1 MB is refused here: read it with `xerscope dalux` on a
workstation, or export a filtered list. A lexicon file sent as a standard is refused (no `[standard]` table) and
never read by the Ask field, which reads the NAS folder only (§10).
A message from the browser is capped at 1 MB (`STREAMLIT_SERVER_MAX_WIDGET_STATE_SIZE`); the
Ask sentence is cut at 300 characters by the page itself. An error shows no traceback on the page
(`STREAMLIT_CLIENT_SHOW_ERROR_DETAILS`), only in the log.

## 6. Create the project

Coming from the earlier all-in-one container: stop and delete it first, and delete its
machine in the Tailscale admin console. This project starts a new node in its own Docker
volume, with a new key; the hostname, and so the URL, stay the same.

First the **`.env`** in `docker/xerscope/`, next to `compose.yaml`: the lines of
`deploy/.env.example`, made on a PC and uploaded (Notepad → Save as → type "All files",
name `".env"` with the quotes). A missing `XERSCOPE_PATH`, `XERSCOPE_AUTH_PATH`, `XERSCOPE_HOST`,
`XERSCOPE_AUTH_HOST` or `XERSCOPE_OIDC_CLIENT_ID` stops the build with its name (§4); `TS_AUTHKEY` and
`TS_AUTHKEY_AUTH` default to empty (a node already in its volume needs none) and
`XERSCOPE_EXPORTS` to `../exports`, so check those by eye.
`XERSCOPE_LEXICON_DIR` defaults to `/docker/xerscope/lexicon`, which on DSM is not the project
folder: unset, Docker creates that path owned by root instead of using the `lexicon/` of §4.

```
TS_AUTHKEY=tskey-auth-...              # first start only (TS_AUTH_ONCE): once the node is up, delete this line and the key in the admin console
TS_AUTHKEY_AUTH=tskey-auth-...         # the same, for the identity node
XERSCOPE_HOST=xerscope.<tailnet>.ts.net
XERSCOPE_AUTH_HOST=xerscope-auth.<tailnet>.ts.net
XERSCOPE_PATH=<random>                 # no slashes
XERSCOPE_AUTH_PATH=<random-2>          # Pocket ID's entry (§3), another value, no slashes
XERSCOPE_OIDC_CLIENT_ID=<client-id>    # §3, first start, step 3
XERSCOPE_EXPORTS=/volume1/<shared-folder>   # exact case
XERSCOPE_UID=<uid>                          # the dedicated account (§5)
XERSCOPE_GID=<gid>
# XERSCOPE_IMAGE=ghcr.io/xerscope/xerscope:1.0.0-rc.1@sha256:<digest>      # the build to run, pinned (§7)
# XERSCOPE_CADDY_IMAGE=ghcr.io/xerscope/xerscope-caddy:1.0.0-rc.1@sha256:<digest>   # the same for Caddy (§7, §8)
# XERSCOPE_MEM_LIMIT=2g                     # the app's memory cap (§7)
# XERSCOPE_LOAD_WORKERS=1                  # files read at once (§7)
# XERSCOPE_DEBUG_PAGE=1                    # the Debug page, for a diagnosis only (§9)
XERSCOPE_LEXICON_DIR=/volume1/docker/xerscope/lexicon     # the Ask lexicon folder (§4, §10): required on DSM
```

Then Container Manager → **Project** → **Create**:

- Project name: `xerscope`
- Path: `/docker/xerscope`
- Source: *Use existing docker-compose.yml* (it finds `compose.yaml`) → Next → Next → Done.
  Leave the Environment fields empty: they do not reach the compose file's `${...}`.

Container Manager pulls the five images (the ghcr pull needs no registry entry) and starts
the stack. Expected after ~40 s, in Container → each container → Log:

1. `xerscope`: `You can now view your Streamlit app`. The `/_stcore/health` check turns
   the container *Healthy*.
2. `tailscale`: `Serve config loaded`, then `funnel` lines. No `funnel: not permitted` (ACL
   step missed) and no `permission denied` on `/var/lib/tailscale` (a host folder from an older
   compose: use the named volume, §11).
   Admin console → Machines → `xerscope`, tag `xerscope`, Funnel badge.
3. `caddy`: `serving initial configuration`. Nothing listening on the NAS: Control Panel
   → Terminal/Network show no 8080/8501; the project's networks are Docker bridges only.
4. `pocket-id`: `Server listening`; `oauth2-proxy`: `HTTPS: listening on [::]:4443`;
   `caddy-auth`: `serving initial configuration`.
5. From a phone on mobile data: `https://xerscope.<tailnet>.ts.net/<random>/` — trailing
   slash included (the page's relative asset URLs need it) → Pocket ID asks for the passkey →
   the app, a "Sign out" link in its sidebar. The same name without the prefix must answer 404.

First certificate: Tailscale asks Let's Encrypt on the first HTTPS request, up to a
minute of `connection reset` before the page comes up.

Once the node is up, the auth key has done its work (`TS_AUTH_ONCE`): delete the `TS_AUTHKEY`
line from `.env`, Project → Action → Build, and revoke the key in the admin console (Settings
→ Keys). Then check that the container no longer carries it, from the NAS's SSH or any PC
with the Docker CLI on the stack:

```bash
docker inspect <tailscale-container> --format '{{.Config.Env}}'   # TS_AUTHKEY= (empty) or absent; never tskey-auth-...
```

`docker inspect` shows every environment variable of a container to anyone who can run it,
which is why the key leaves the file as soon as the node exists. Container Manager shows the
same list under Container → `tailscale` → Details → Environment.

## 7. Update, rollback, change a secret

Nothing auto-updates: an update is a decision. Project → `xerscope` → **Action**:

| Want | Do |
|---|---|
| new app, Caddy, Tailscale, oauth2-proxy or Pocket ID build | Container → Image → the image (`ghcr.io/xerscope/xerscope`, `ghcr.io/xerscope/xerscope-caddy`, `ghcr.io/xerscope/xerscope-tailscale`, `ghcr.io/xerscope/xerscope-oauth2-proxy`, `ghcr.io/xerscope/xerscope-pocket-id`, or their Docker Hub copies) → Update, then Project → Action → **Build** (recreates from the new image; the node state is kept, the URL does not change) |
| pin a build | `.env`: `XERSCOPE_IMAGE=ghcr.io/xerscope/xerscope:1.0.0-rc.1@sha256:<digest>` (and `XERSCOPE_CADDY_IMAGE`, `XERSCOPE_TAILSCALE_IMAGE`, `XERSCOPE_OAUTH2_PROXY_IMAGE`, `XERSCOPE_POCKET_ID_IMAGE`), Build; how to read the digest and bump it: below. Rollback = the previous digest, Build |
| a new reader, a reader gone | §3 "Enrol a reader", "Remove a reader": no Build |
| sign everybody out | a new `secrets/cookie_secret`, Build: every session cookie stops being valid |
| new `deploy/` files (a merged PR changed `Caddyfile`, `compose.yaml` or `tailscale-serve.json`) | copy the changed files over the ones in `docker/xerscope/`, keep `.env`, add any new variable from `.env.example`, Build |
| certificates near expiry | `sh pki.sh <app-uid>` (§3), Build |
| new prefix | `.env` → `XERSCOPE_PATH` → Build; the old URL goes 404 at once |
| new entry for Pocket ID | `.env` → `XERSCOPE_AUTH_PATH` → Build; old pass cookies and links stop working, readers see nothing (oauth2-proxy takes the new one) |
| new Tailscale key | only for a new node: Project → Stop, Container Manager → Volume → delete `xerscope_tailscale-state`, new key in `.env`, Build; delete the old machine in the admin console |

### Pinning and upgrading the image

`compose.yaml` defaults to `:latest` so a first start needs no value, but `latest` moves with
every merge to `main` and a tag (`latest`, `sha-<short>`, `1.0.0-rc.1`) can be pushed again by
whoever holds a push token. The NAS runs a digest: the content hash of the image index,
which cannot change. A release tag in front of it (`1.0.0-rc.1@sha256:…`) keeps the line readable;
Docker checks the digest only.

Read the digest of a published build, from a PC:

```bash
# the image index (multi-arch manifest list) of a tag, without pulling it
docker buildx imagetools inspect ghcr.io/xerscope/xerscope:1.0.0-rc.1 | head -3        # Digest: sha256:...
# or from the registry API, no Docker needed (an anonymous pull token for a public package)
TOKEN=$(curl -s 'https://ghcr.io/token?scope=repository:xerscope/xerscope:pull' | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
curl -sI -H "Authorization: Bearer $TOKEN" -H 'Accept: application/vnd.oci.image.index.v1+json' \
  https://ghcr.io/v2/xerscope/xerscope/manifests/1.0.0-rc.1 | grep -i docker-content-digest
# or, after a pull: docker inspect ghcr.io/xerscope/xerscope:1.0.0-rc.1 --format '{{index .RepoDigests 0}}'
```

The `publish` job of the `tests` run prints the same value (`pushing manifest for …@sha256:…`), and the GitHub
package page (Packages → `xerscope` → the tag) shows it. Before pinning, check who built it:

```bash
gh attestation verify oci://ghcr.io/xerscope/xerscope@sha256:<digest> --owner Xerscope   # the commit and the workflow run
docker buildx imagetools inspect ghcr.io/xerscope/xerscope@sha256:<digest> --format '{{json .Provenance}}'   # BuildKit's SLSA provenance
docker buildx imagetools inspect ghcr.io/xerscope/xerscope@sha256:<digest> --format '{{json .SBOM}}'         # the SPDX SBOM
```

A release is cut on `main` by its maintainer: `CHANGELOG.md` gets the version and the date,
then `git tag v1.0.0-rc.1 && git push origin v1.0.0-rc.1`; the tag runs `tests`, whose last job, once
every other passed, calls `image.yml`, which publishes
`ghcr.io/xerscope/xerscope:1.0.0-rc.1` and the four others, `xerscope-caddy:1.0.0-rc.1` to `xerscope-pocket-id:1.0.0-rc.1` (and
the Docker Hub copies) next to `latest`. Nothing but a tag on `main` publishes a version.

To bump: read the new release's digest as above, replace the `XERSCOPE_IMAGE`,
`XERSCOPE_CADDY_IMAGE`, `XERSCOPE_TAILSCALE_IMAGE`, `XERSCOPE_OAUTH2_PROXY_IMAGE` and
`XERSCOPE_POCKET_ID_IMAGE` lines in `.env` (they move together: a bump of a
`deploy/<name>/Dockerfile` is a new build of that image), copy any changed `deploy/`
file (previous row), Project → Action → Build. Keep the previous lines in a note: rolling back
is putting them back and building again. `docker ps --format '{{.Image}}'` on the stack (or
Container → Details → Image) shows what runs.

Release bumps: Dependabot opens a PR on the pinned images of `deploy/<name>/Dockerfile`. After merge, a
bump is a new `xerscope-<name>` image (update it as above). Tailscale, oauth2-proxy and Pocket ID are
compiled from their release's source: the version named in the build stage is bumped by hand on that
PR (`tests/test_docker.py` refuses two different releases). A scan finding with a fix is built in,
never excepted; once a release carries the fixes, its published image is enough again. The `caddy-ratelimit` version in
`deploy/caddy/Dockerfile` is bumped by hand, with the caddy tags.

**Memory.** Each container has a memory and a PID cap, and every tmpfs a size
(`deploy/compose.yaml`: `tailscale` and `caddy` 256 MB and 128 PIDs, `xerscope`
`XERSCOPE_MEM_LIMIT` and 256 PIDs, `lexicon-init` `XERSCOPE_MEM_LIMIT` and 64 PIDs): past its cap the kernel kills that container alone, Docker restarts
it, and the NAS keeps its RAM. The app's cap is `XERSCOPE_MEM_LIMIT`, default `2g`. Measured
on a synthetic 43 MB export (97,121 activities): 0.95 GB at the peak of parsing, Streamlit's
cached copy included; a DCMA check on it, 0.9 GB on its own; each further file of that size
held in the session adds about 0.75 GB. A real export carries wider rows, so fewer
activities per MB: after loading the usual weeks, read the app's memory in Container Manager
and keep the cap above it, within what the NAS can spare. If the Project's build output says
`Your kernel does not support memory limit capabilities`, Docker dropped the cap. There is no
CPU quota on purpose: Docker refuses to create a container with one on a kernel without CFS
bandwidth control.

**Files read at once.** On Done the app reads the chosen files on `XERSCOPE_LOAD_WORKERS`
processes (default `1` here). Each holds the export it reads, about 1 GB at the peak for 40 MB,
plus about 0.13 GB for its own Python, inside the same cap, while the app keeps the files already
read (0.75 GB each). At the end of a load the peak is about `weeks × 0.75 + workers × 1.1` GB for
exports of that size: 6 weeks on 2 workers, 6.7 GB, needs `XERSCOPE_MEM_LIMIT=8g`; the default
`2g` holds one file at a time and a couple of weeks. Two workers read about 1.8 times faster than
one. The app never starts more than two (`MAX_WORKERS`, `app/reading.py`): a higher value reads as 2.
Raise both values together, then read the peak in Container Manager as above.

## 8. Image on Docker Hub

A **public** Docker Hub repository pulls without a registry login: steps 1 and 2 below, skip
step 3. Anyone holding the Read & Write token can push a `latest` the NAS would pull at
the next Update, so pin `XERSCOPE_IMAGE` to a digest (§7).

A private ghcr package needs a GitHub token on the NAS, which Container Manager does not
handle. Keep the image private on Docker Hub instead, where Container Manager logs in
natively:

1. hub.docker.com → Create repository `xerscope`, **Private** (the free plan includes one),
   and `xerscope-caddy`, **Public**: Caddy and its module only, the Caddyfile and the
   secrets are mounted at run time. Create both before the first run: a push to a missing
   repository creates it with the account's default visibility. Account settings →
   Personal access tokens: one **Read & Write** for GitHub, one **Read-only** for the NAS.
2. GitHub → repository → Settings → Secrets and variables → Actions: secrets
   `DOCKERHUB_USERNAME` (`<docker-hub-login>`) and `DOCKERHUB_TOKEN` (the Read & Write one);
   variable `DOCKERHUB_IMAGE_OWNER` = `<docker-hub-login>`. Actions → `tests` → the latest run
   on main → Re-run all jobs; once it passes, its `publish` job pushes both images to both registries
   (`image.yml` publishes only a commit whose `tests` run passed).
3. NAS: Container Manager → Registry → Docker Hub → Settings → Edit → login + the read-only
   token → **Use**.
4. `.env`: `XERSCOPE_IMAGE=<docker-hub-login>/xerscope:latest` and, if ghcr is out of reach
   for Caddy too, `XERSCOPE_CADDY_IMAGE=<docker-hub-login>/xerscope-caddy:latest` (nothing
   to edit in `compose.yaml`). Build.

If Build still answers `pull access denied`, the project's pull does not use the registry
login: pull once from Container Manager → Registry (search the image) or Image → Add, then
Build; Compose starts from the local image without pulling again.

The ghcr package can stay private: only the NAS reads the Docker Hub copy.

## 9. Security checklist

- [ ] Package public = source already public; nothing else in the image (no data, no secret: `tests/test_docker.py` pins it).
- [ ] Tailscale key: tagged, single-use, non-ephemeral; once the node is up, delete it from the admin console and its line from `.env`, Build (`TS_AUTH_ONCE`: it is never replayed, the node lives in the volume), and `docker inspect <tailscale-container> --format '{{.Config.Env}}'` shows no `tskey-auth-` value (§6).
- [ ] Tailscale container: userspace networking (`TS_USERSPACE`: no TUN device, no route, no DNS change on the NAS, no capability) and no diagnostic logs sent to Tailscale (`TS_NO_LOGS_NO_SUPPORT`).
- [ ] Tailnet policy: tagged nodes reach nothing (`grants` source `autogroup:member`, §3).
- [ ] App and Caddy images pinned by digest (`:1.0.0-rc.1@sha256:…`, §7), not by `latest`; the build verified with `gh attestation verify`; the Dockerfiles' base images are pinned the same way (`Dockerfile`, `deploy/caddy/Dockerfile`).
- [ ] Memory and PID caps on the eight containers, bounded tmpfs, read-only root filesystems; no CPU quota (§7). The build output carries no `does not support memory limit`.
- [ ] `lexicon/` (§10): owned by the app's account, mode 700; `curated/` read-only in both containers, `generated/` written by `lexicon-init` only, `suggested/` by the app only (purged by `lexicon-init` and by the app). `lexicon-init` is not started by Build (profile `lexicon`, §10).
- [ ] The visitor cannot type a folder path nor upload an XER (`XERSCOPE_DATA_LOCKED`), sees no traceback (§5) and no Debug page (`XERSCOPE_DEBUG_PAGE` unset). `XERSCOPE_DEBUG_PAGE=1`
  in `.env`, then Build, puts the page back for a diagnosis: it shows whoever holds the URL how the app
  read every loaded file (block 12, the server's runtime, stays hidden on this stack); remove the line
  and Build again after.
- [ ] Caddy answers every request, 404 and the redirect to sign in included, with `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, `Content-Security-Policy` (`default-src 'self'`: the browser loads scripts, styles, fonts and images from the app alone and connects to it alone, websocket included; `frame-ancestors 'self'`; `object-src 'none'`; `base-uri 'none'`), `Strict-Transport-Security` (with `includeSubDomains`) and `Permissions-Policy`, and `Connection: close` except on a WebSocket handshake (the CI job `deploy` runs the stack and checks them); no `Server` header except on the 401; `Set-Cookie` gets `Secure`; `/_stcore/metrics` and `/_stcore/agent/*` answer 404 after the sign-in; downloads (`/media/*`) and the page itself (`/`, `index.html`) carry `Cache-Control: no-store`: the visitor's browser keeps the public JS chunks, never a download nor the HTML shell (the schedule data travels on the websocket and is never cached).
- [ ] `docker` shared folder readable by your account only (`.env`: keys in clear; `secrets/` and `pki/*.key` mode 600).
- [ ] No `ports:` anywhere. `egress` network for the two tailscaled only; `internal` (Caddy, oauth2-proxy, the app) and `identity` (caddy-auth's node, oauth2-proxy, Pocket ID) have no gateway: the app reaches nothing, the LAN does not reach it, and the public identity node cannot reach it either.
- [ ] Caddy: `admin off`, `default_bind 127.0.0.1`; the log keeps the visitor's IP (`trusted_proxies`, loopback only) and the path, with the prefix replaced by `<prefix>` in the request line, Referer and redirect in the access log, and in the request line and Referer in the error log (global `log` block); it drops Streamlit's XSRF token and session id (WebSocket subprotocol) and the downloaded file's name (the tables export carries the project code).
- [ ] Caddy answers 403 to a sign-out started by another site and to a WebSocket whose Origin is not `https://<XERSCOPE_HOST>`; signing out clears the site's cookies and storage; more than 30 uploads in ten minutes get 429, a body over 2 MB gets 413.
- [ ] Caddy refuses with 429, before any sign-in work, a visitor over 300 requests a minute (on each node; per IPv4 address, per IPv6 /64; the CI job `deploy` checks both); the two Caddy containers run the `xerscope-caddy` image (§2 step 3: `list-modules` shows `rate_limit`).
- [ ] One account per reader, passkeys only (Pocket ID: user verification required, sign-ups off, no email code); `readers/emails.txt` lists exactly the readers of the day; sessions last 8 h at most and end after 30 min without action (ADR-0031).
- [ ] caddy-auth answers 404 to any request without its entry (`XERSCOPE_AUTH_PATH`) or the pass cookie the entry sets; the entry is masked in both Caddys' logs.
- [ ] caddy-auth answers 404 on the device flow, PAR, introspection and the email code, 405 on a POST to `/authorize`, 400 on an authorization request without PKCE S256 (the CI job `deploy` checks them).
- [ ] Every hop inside the stack is TLS with the CA of `pki.sh`, valid for another month at least (`openssl x509 -enddate`).
- [ ] Review the logs now and then: Caddy's (one IP per reader, the paths you expect) and Pocket ID's audit log (Settings → Audit log: sign-ins, by reader, with IP and browser).

## 10. The Gantt "Ask" field

The Gantt & WBS page takes a sentence ("critical not started in civil works", "jalons en retard")
and turns it into its own filters, a one-sentence answer and a population funnel
(`analysis/query.py`, the grammar in `analysis/ask/`): a keyword grammar over the file's lexicon (WBS, activity codes,
resources, activity-name words), the company's trade words and the files' variants, typos
read at a lower confidence. Nothing else runs: no model, no container, no network access.
Measured on the demo with the tests' generic lexicon (`tests/asklex.py`): 100 % of
`tests/ask/dev.toml`, 100 % of the held-out sentences, 100 % of the demo's own lexicon
(`ask-bench --self`); on a company's file, `xerscope ask-bench <folder> --self --lexicon
<folder>/curated --anonymize` counts the labels its lexicon misses, by kind, without naming anything;
without `--anonymize`, on the PC that holds the file, it names them.

**The lexicon folder lives on the NAS only.** No lexicon file is in the repository or the
image (`tests/test_docker.py` checks every `.toml` packaged), none can be uploaded (the
standard upload refuses one, §5) and none can be downloaded from the app.
`XERSCOPE_LEXICON_DIR` (default `/docker/xerscope/lexicon`; on DSM the full path,
`/volume1/docker/xerscope/lexicon`) holds three folders, created by hand in File Station,
owned by the `XERSCOPE_UID` account and readable by it only (Docker would create a missing
one owned by root, and the containers could not write it). Compose mounts it at `/lexicon` in both
containers, and the app and the CLI read it from `XERSCOPE_LEXICON` (`/lexicon` in the `xerscope`
service; unset, the Ask field reads no lexicon folder):

| Folder | Written by | Read by the Ask field | Holds |
|---|---|---|---|
| `generated/` | `lexicon-init` only, when you run it | `variants.toml` only, less the refusals | `variants.toml`: the exports' variants per source column, plurals and abbreviations (`analysis/ask/generated.py`); `report.txt`: groups per column, those new since the last run, and the section "to review (one letter apart, not used)": one pair per line with its column, never read by the Ask field |
| `curated/` | you, by hand; read-only in both containers | yes | `*.toml`: trade words (`[[group]] words = ["CVC", "HVAC"]`) and refusals of generated groups (`[[refuse]] column = "PROJWBS.wbs_name"`, `words = ["fondation", "fondations"]`: the generated group holding all those words is dropped; a refusal wins over `generated/`) |
| `suggested/` | the app only, appending | no | `suggestions.toml`: one `[[suggestion]]` per click on a "Did you mean" label: the unknown word, the label, its source column, the filter (facet, value) and the date, never the sentence asked |

Two words one letter apart are never read as one: on public XER files that rule joined
different words ("screed" / "screen", "coarse" / "course", "lighting" / "lightning") and
nothing in the files tells them from a typo ("gybsum" / "gypsum"). Read the "to review"
section of `report.txt` after a run and copy each true typo into a `curated/` file
(`[[group]] words = ["gybsum", "gypsum"]`).

A word taught by a click holds for the visitor's session at once; for every session, copy
it into a `curated/` file, then Build (the app reads `curated/` once per process, like `generated/`). A suggestion older than 90 days whose word `curated/` does not
hold is purged by `lexicon-init` and by the app at its next click, under the same lock: a
stack where `lexicon-init` is not run for months still keeps none past 90 days. `xerscope lexicon /lexicon/curated` checks the curated files (a bad
file is named and the exit code is 1, never fatal to the app; Debug block 14, wherever the Debug page is on, lists the load errors,
each as its file and where it fails: line and column, byte (a file not saved as UTF-8), group or refusal number; never the words it holds).

`lexicon-init` (`deploy/compose.yaml`) runs `xerscope lexicon build /data --out /lexicon`
with the app's image and account, no network (`network_mode: none`), a read-only root
filesystem, no capability, `no-new-privileges`, the exports read-only and the lexicon
read-only but for `generated/` and `suggested/`. Both must exist: a missing one stops it
with `error: create <folder> owned by the app account, see docs/deploy.md §10` and exit
code 1 (it never creates one: Docker would make it root's). Files are replaced through a temporary file
and a rename, created 0600 (`mkstemp`); its log holds counts only.

Each export is checked before the generation and skipped if it fails, the others still read:
read without error (`unreadable`), its `%E` end line present (`incomplete`, a file still being
copied), the tables `TASK` and `PROJWBS` present (`missing table TASK`, `missing table
PROJWBS`), a project to select (`no project`), at most 64 MB (`too large`: a 40 MB export
peaks at about 1 GB parsed, §7, and the default memory cap is 2 GB; `LEXICON_MAX_BYTES` in
`cli.py`). The exports are read one at a time and only their words kept, so the peak is the
largest export's, whatever their number. `report.txt` ends with a section `skipped (not read):`, one `<file>: <reason>` per
line; the log says `<n> file(s) skipped, named in generated/report.txt` and never names an
export (their names are often the project's), nor quotes one. When no export passes (or the
folder holds none), `generated/` is left as it is, the log says `error: no valid XER file in
the source folder (<n> skipped), generated/ left as it is` and the exit code is 1; the
suggestions are then not purged either (the app still purges them at its next click).

**When to run it.** `lexicon-init` is in the compose profile `lexicon`: `docker compose up`
and Container Manager's Build leave it out, and the app never waits for it. The app starts
with the `generated/` the last run left (none before the first run: the Ask field then reads
`curated/` and the variants it derives in memory from the loaded files). Run it after new
exports have landed, or before reviewing `report.txt`, from the project folder (a curated
refusal needs no run: `generated/` is written unfiltered and the app drops the refused groups
when it reads it, so a Build is enough):

```
docker compose run --rm lexicon-init
```

Compose enables the profile of a service named on the command line by itself (Docker docs,
"Using profiles with Compose"). On the NAS, Container Manager has no button for it: enable
SSH (Control Panel → Terminal & SNMP), then `cd /volume1/docker/xerscope && sudo docker
compose run --rm lexicon-init`, and disable SSH again. The output is one line per column
(`<column>: <n> group(s), <k> new`), a total (`<n> group(s) from <k> file(s) written, <m> new`),
the skipped line if any, then `suggestions: <kept> kept, <purged> purged`, exit code 0
(1 when `suggestions.toml` was edited by hand into something that is not TOML: it is left as it is). The app reads `generated/` and `curated/` (trade words and refusals) once per process:
Project → Action → Build to use the new files (on a PC, `docker compose restart xerscope`).

Threat model of the folder, written from a web page. *Who writes:* any reader signed in
reaches the teach buttons. *What they control:* the unknown word (any text typed
in the Ask field) and the choice among the labels offered (the file's own labels). *What
stops them:* the file name is fixed (`suggestions.toml`, no path from the input); word and
label are NFKC-normalised, at most 64 and 160 characters, letters, digits and
`` .-_'&/()·,:+#`` only (no control character, newline, bracket, quote, backslash, `=` or
invisible Hangul filler),
written through `json_quote`, so no TOML table can be injected; one exclusive `flock`
serialises the size check and the append; the file stops at 256 KB (a refusal shows a
neutral line that does not repeat the word); it is opened with `O_NOFOLLOW` (a symlink put
in its place is not followed) and created 0600; nothing is printed or logged. *What it cannot
reach:* the Ask field of any session, since `suggested/` is read by nothing until you copy a
word into `curated/`; `curated/` and `generated/`, read-only in the app. *What is left:* a
visitor can fill `suggestions.toml` up to its cap with distinct words (one correction, word,
label and column, is kept once; past the cap the corrections stop being recorded, the app
keeps working), and the words typed land on the NAS for up to 90 days.
`tests/test_ask_suggested.py` has one test per guard.

A language model was measured against this and not kept (its measurement client has since
been removed): understanding the sentence,
Qwen3.5-2B Q4 reached 55 % of the held-out sentences against the grammar's 100 %, in
about 19 s a sentence on a 4-core x86 faster than the NAS; summarising an answer from
computed values, 17 of 20 summaries passed a value check and about a third of those
misused a value when read. The backlog says what would change that measurement.

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Build: `unauthorized` / `pull access denied` on ghcr | the package is private | make it public (§2 step 2), or use the Docker Hub copy (§8) |
| `manifest unknown` | tag typo; owner must be lowercase `xerscope` | check the `publish` job of that tag's `tests` run |
| tailscale log `permission denied` `/var/lib/tailscale`, then `state "NoState", waiting` in a loop | the state is a host folder (an older compose): root without capabilities cannot write there | use the named volume of `deploy/compose.yaml` |
| `funnel: not permitted` | ACL `nodeAttrs` missing or key not tagged | fix ACL, new tagged key, delete the `xerscope_tailscale-state` volume, Build |
| `Serve config loaded` absent | `tailscale-serve.json` not mounted or invalid JSON | File Station → check the name; validate the JSON |
| 404 on the full URL | URL ≠ `XERSCOPE_PATH`, or a slash inside the variable | value without slashes, URL `/<random>/` (`/<random>` alone redirects there) |
| 502, Caddy log `dial tcp <ip>:8501: connection refused` with the app *Healthy* | Caddy resolves `xerscope` to the tailscale container (its hostname, in the `/etc/hosts` of the namespace Caddy shares) | upstream `app:8501`, the app's network alias, as in `deploy/` (check: caddy → Terminal → `getent hosts app`) |
| 502 | app not healthy yet, or `/data` unreadable | wait 40 s; xerscope log; §5 |
| caddy or caddy-auth restarts, log `exec /usr/bin/caddy: operation not permitted` | an `xerscope-caddy` image older than this `compose.yaml`: its binary carries a file capability the compose file no longer allows | update the Caddy image (§7), Build |
| caddy or caddy-auth restarts, log `permission denied` on `/etc/caddy/Caddyfile` or `/pki/ca.crt` | the file is not readable by uid 65532, the account Caddy runs as | `chmod 644 Caddyfile Caddyfile.auth pki/ca.crt` (§4), Build |
| sign-in loops back to Pocket ID | the reader is not in `readers/emails.txt`, or their Pocket ID email differs | the same email in both (case does not matter) |
| 502 on every page, caddy log `x509: certificate signed by unknown authority` or `certificate has expired` | `pki/` from another run of `pki.sh`, or expired | `sh pki.sh <app-uid>`, Build (§3) |
| Pocket ID: `invalid redirect URI` | the client's callback URL differs from `https://<XERSCOPE_HOST>/<XERSCOPE_PATH>/oauth2/callback` | correct it in Pocket ID → OIDC clients |
| the page stays blank, Caddy log `_stcore/stream` with `"status": 403` | `XERSCOPE_HOST` is not the name in the address bar: the WebSocket's Origin is compared with it | the node's name without `https://` or a slash, in lower case, in `.env`; Build |
| 429, Caddy log `"status": 429` | over 300 requests a minute from one address (a crawler, a retry loop, or many people behind one company proxy; one first visit is ~125) | wait a minute; if it is real use, raise `events` in `deploy/Caddyfile`, Build |
| caddy log `unrecognized directive: rate_limit` | the stock `caddy` image runs instead of `xerscope-caddy` | `compose.yaml` and `.env` (`XERSCOPE_CADDY_IMAGE`) as in `deploy/` |
| app lists no file | `XERSCOPE_EXPORTS` path/case, or permission | §5 |
| the app container restarts while files load (Container Manager: exited, then running) | the memory cap: the kernel killed it | load fewer weeks at once, or raise `XERSCOPE_MEM_LIMIT` in `.env` within the NAS's free RAM (§7), Build |
| old node still listed in the admin console | state folder emptied | delete the stale machine there |
