# IT deployment guide

Français : [Guide de déploiement pour la DSI](it-deployment-guide.fr.md)

This guide describes how xerscope is delivered, what it needs from a host, and what it leaves to the
organisation that hosts it. It is written for the IT department and the security officer (RSSI) of
an organisation that handles sensitive information and plans to host xerscope for a team of
planners.

## Purpose, audience and status

xerscope reads weekly Primavera P6 schedule exports (`.xer`) and reports on them. It is delivered as
a Python package, as container images (the web app, and the five components that stand in front of it in option C)
and as two Compose files.

You decide the sensitivity of the data, the zone, the accreditation (homologation) and the hardening
of the host. The guide gives you facts that you can check in the repository, and it makes no claim
of compliance, certification or accreditation. Where it cites a French reference document, it says
how the shipped files stand against that document and stops there.

Three status words have a fixed meaning. *Not provided*: the repository holds nothing on the point.
*Not established*: the files do not settle it. *Left to the host*: the decision or the setting is
yours.

### Deployment options and their test status

Table 1 lists the four ways to run the web app and what the project tests for each.

**Table 1.** Deployment options and their test status

| Option | What it is | Shipped | Tested by the project |
|---|---|---|---|
| A | A planner's workstation, `uv run xerscope app`, loopback only | Yes: the source tree and [`uv.lock`](../uv.lock) | The test suite runs in CI on Python 3.11 and 3.14 on each push to `main` and on each pull request. The packaged setting `address = "localhost"` keeps the app on the loopback interface |
| B | The local image with [`compose.yaml`](../compose.yaml), published on the host's loopback, no authentication | Yes | [`tests/test_docker.py`](../tests/test_docker.py) pins the loopback publication, the non-root user, the build from the lockfile and the build context. The CI job `container` builds the image, starts it, reads `/_stcore/health` on port 8501, reads a mounted folder and runs every page inside the image on the demo files |
| C | The remote stack [`deploy/compose.yaml`](../deploy/compose.yaml): Tailscale Funnel and Caddy on two nodes, oauth2-proxy and its session store, Pocket ID, the app | Yes | `tests/test_docker.py` pins the layout. The CI job `deploy` runs the stack without the app and without a tailnet login, behind a TCP relay, with certificates from Pebble, Let's Encrypt's test server, and checks its answers ([`tests.yml`](../.github/workflows/tests.yml)). The workflow [`signed-in.yml`](../.github/workflows/signed-in.yml) signs a reader in with a passkey against the whole stack. It then starts the services of the two-machine layout alone and checks that they have no way out; no test of the project covers your firewall. No test exercises Funnel, the tailnet policy or the certificate of Let's Encrypt itself |
| D | An internal server behind your own reverse proxy and authentication, without Tailscale | No | No |

The Docker procedures of this guide combine the shipped files with standard Docker and Compose
commands. The project tests the properties named in table 1, not each procedure from end to end.

### Versions

The guide describes the repository as it stood on 2026-12-24; where it and a linked file differ, the file is right.
The package version is `1.0.0rc1`
([`pyproject.toml`](../pyproject.toml)), and [`CHANGELOG.md`](../CHANGELOG.md) lists what
it holds; its git tag and image tag are written `v1.0.0-rc.1` and `1.0.0-rc.1`. The command line has no `--version` option and the app
shows its version on no page.

The software is proprietary: [`LICENSE`](../LICENSE) states that no licence is granted. The
embedded fonts are under the SIL Open Font License 1.1 ([`NOTICE`](../NOTICE)).

## System summary

xerscope is a reading tool. It parses the exports that planners produce each week, recalculates the
schedule, runs quality checks, and draws pages (Gantt, earned value, changelog, milestone trend). It
never writes to an export and never connects to a P6 database.

### Components, users and data

The web app is a Streamlit application started by the `xerscope app` command. The same package
provides a command line (`check`, `export`, `sample`, `lexicon`, and eight other commands). The
Caddy, Tailscale, oauth2-proxy, Valkey and Pocket ID images belong to option C only.

Two kinds of people use a deployment. Planners open the pages in a browser. An administrator of the
host installs the files, places the exports in a folder and holds the secrets. Everything runs on
your host: the shipped files give the supplier no access to a deployment, and usage statistics are
off in the packaged Streamlit settings (`gatherUsageStats = false`).

The app reads `.xer` files, and P6 XML exports when they hold a baseline. It also reads standards
written as `.toml` files and, on two pages, small `.csv` reports exported from P6. The Site items page
reads a Dalux list export (`.xlsx`) with its column file (`.toml`), and the Report page a report
layout (`.toml`). A schedule holds
activity names, WBS names, activity codes, user defined field values, resources, dates, durations,
units, costs and logic.

You decide how sensitive those files are, and classified information is outside the scope of this
guide. The repository holds no real schedule: the demo series written by `xerscope sample` is
synthetic (eight files, `PRJ-ALPHA_2026-08-31.xer` to `PRJ-ALPHA_2026-10-19.xer`).

### What is stored, and where

The design keeps schedule data in memory: an export that is never copied cannot be left behind.
Table 2 gives the details and the exceptions.

**Table 2.** Where data is stored, and for how long

| Place | What it holds | Lifetime |
|---|---|---|
| Session memory of the app | Uploaded bytes, parsed files, computed results (at most 128 cached results per session), anonymiser mappings (at most four sets) | The session. How long Streamlit keeps a session after the browser leaves is not set by xerscope |
| Process memory of the app | The lexicon of the **Ask the schedule** field, read once per process; in option C, the list of sign-ins seen and ended (the reader's `sub`, times, browser) | The process |
| Temporary directory | An uploaded file over 1 MB passes through a temporary file while it arrives, unnamed on Linux and deleted when read (Streamlit's upload handler, as its source reads). In both Compose files `/tmp` is a tmpfs, that is, memory | The upload |
| Lexicon folder (option C) | `generated/variants.toml` and `generated/report.txt`, written by `lexicon-init`; the app writes nothing there | Replaced at each run |
| Volumes `tailscale-state` and `tailscale-auth-state` (option C) | The identity of each of the two Tailscale nodes | Until the volume is removed |
| Volume `issuer-keys` (option C) | Pocket ID's public keys, which the app checks ID tokens with | Written again at each start of the stack |
| Folder `pocket-id-data/` (option C) | The readers' accounts (name, email), their passkeys' public halves, the audit log of sign-ins | Until deleted; the audit log 90 days |
| Folders `secrets/`, `pki/`, `readers/` (option C) | Three secret values; the internal CA and the keys of the hops; the list of the readers' account identifiers | Until deleted |
| Folder `caddy-data/` (option C) | The certificate, the private key and the ACME account of each public name | Across restarts, until the folder is deleted |
| Container logs, and the logs machine if you set one up (option C) | See [Logging](#logging) in this guide | The Docker service's setting; 90 days on the logs machine |
| Exports folder | Your files, mounted read-only (`:ro`) in both Compose files | Yours |

Downloads are built in memory. xerscope uses no Streamlit data cache (`st.cache_data`,
`st.cache_resource`), so one visitor never sees the files another visitor loaded through the app's
code.

### Personal data in an export

An export can identify people, which matters for your processing register. The CNIL defines personal
data as "toute information se rapportant à une personne physique identifiée ou identifiable." Table
3 lists what the code reads.

**Table 3.** Personal data in an export

| Data in the file | Shown by the app | Written in a plain download |
|---|---|---|
| Header line (`ERMHDR`): login and full name of the exporting user, database name | No: only the version and the product | No |
| Resources: `rsrc_name`, `rsrc_short_name` (a resource can be a named person) | Yes: task panel, changelog, labels of the **Ask the schedule** field | Yes: `fact_assignment` holds `rsrc_id`, `rsrc_short_name`, `rsrc_name` |
| Activity names, WBS names, activity code values, user defined field values | Yes | Yes |
| P6 audit columns (`create_user`, `update_user`) | No: no code reads them | No |
| Dalux list export: item subject (free text), number, room, lot, status, creation date ([`dalux/columns.toml`](../src/xerscope/dalux/columns.toml); the description is not read) | Yes, on the Site items page | Number, room, lot, open or closed and creation date; no subject |

The pages always show the files' own data. The sidebar switch **Anonymous exports** is on by default
and changes downloads only. With the switch on, Task IDs, WBS, project, resource, role and OBS codes
become `X<kind><hex>` codes derived with HMAC-SHA256 under a key drawn for the session. Names are
rebuilt from the new codes, costs are set to 0, any text but the words of xerscope and P6 is
emptied, and the header's user fields
become `ANON`. A file that still holds an original value is refused instead of being handed out.
Dates, durations, units and logic are unchanged; the names of the units of measure become `Unit 1`, `Unit 2`.

Any reader can turn the switch off for a session, and no setting forces it. With the switch off,
the tables export is named `<project code>_xerscope_<format>.zip`. In option C several places keep traces of
readers: the logs of the two Caddys (IP address), Pocket ID's accounts and audit log (email, address, browser) and the
app's list of sign-ins ([security.md](security.md)).

For your register, two points follow from the shipped files. The purpose of the processing is left
to the host: the software reads the exports and draws the reports named in the system summary, and
nothing else. As for who can see the personal data, every person who can open the app sees the same
pages, because the app has no role. The administrator of the host can read the exports folder, the
lexicon folder and the logs. The shipped files give the supplier no access.

## Regulatory frame and accreditation inputs

Which regime applies to your deployment follows from who you are and what the schedules hold. The
supplier asserts nothing about it. This section records what the French reference documents say, so
that you can place xerscope in your own analysis. For the full citations, see
[References](#references) in this guide.

### Regimes left to your determination

Table 4 lists each regime with what the cited documents state.

**Table 4.** Regimes and what the cited documents state

| Regime | What the cited documents say | Source |
|---|---|---|
| RGS | The homologation guide lists it among the regulations that make accreditation mandatory, for systems "traitant d'informations entre administrations ou entre administrations et administrés". The RGS is cited through that guide only | ANSSI and DINUM homologation guide, Version 2.2 – Mars 2026 |
| Decree on the State's information system | Named as "décret n°2022-513 du 8 avril 2022 relatif à la sécurité numérique du système d'information et de communication de l'Etat". Cited through that guide only | Same guide, §2.4 |
| II 901 | "Tout SI sensible doit être homologué. Toutes les interconnexions de ce SI doivent également être homologuées." For Diffusion Restreinte information, "l'application de l'II 901 est obligatoire."; for ordinary information, "ni l'IGI 1300 ni l'II 901 ne s'appliquent." The instruction is cited through that guide only | ANSSI-PG-075, Version 1.2, 24/09/2021 |
| IGI 1300 | "La mention Diffusion Restreinte n'est pas un timbre de classification mais une mention de protection." "La transmission d'informations Diffusion Restreinte est interdite sur le réseau Internet ou sur tout autre système d'information non homologué Diffusion Restreinte, sauf à faire l'objet de mesures de protection particulières". The wording of the two quotes is not established: compare it with the instruction before you rely on it | SGDSN, IGI 1300, file `igi-1300-20210809.pdf` |
| LPM, vital-importance operators | "Ces obligations s'appliquent aux systèmes d'information d'importance vitale (SIIV) désignés par les OIV et comprennent la déclaration d'incidents, la mise en œuvre d'un socle de règles de sécurité". A 2016 brochure: not evidence of the code de la défense as it stands | SGDSN brochure "La sécurité des activités d'importance vitale – Objectifs et enjeux" |
| NIS 2 | "La transposition de la directive NIS 2 en France est en cours." The ReCyF referential is a working document ("VERSION DE TRAVAIL") | ANSSI NIS 2 page, as published on 2026-11-26; ReCyF, Version 2.5 du 17/03/2026 |
| SecNumCloud | "Ce document constitue le référentiel d'exigences applicables à un prestataire de services d'informatique en nuage (SecNumCloud), ci-après dénommé le « prestataire »." Whether it concerns a server in your premises is not established | SecNumCloud referential, Version 3.2 du 8 mars 2022 |
| GDPR | Security "s'impose à tout responsable de traitement et sous-traitant à travers l'article 32 du Règlement général sur la protection des données (RGPD)." "Le registre est prévu par l'article 30 du RGPD." | CNIL, security guide (sheets dated 14 mars 2024; the sentence on article 32 is on <https://www.cnil.fr/fr/securite-avant-propos>) and register page (13 avril 2018) |

Whether the supplier is a "sous-traitant" in the GDPR sense is not answered by those pages. It
depends on whether the supplier processes data on your behalf, and nothing in the shipped files
gives the supplier access to your data.

The shipped files target a workstation (options A and B) and, for option C, a Linux host with
Docker Compose (`deploy/compose.yaml`). If you choose a cloud offer instead, the
questions that SecNumCloud raises for sensitive systems are yours. The ANSSI guide on cloud hosting
notes that the qualification "ne préjuge en revanche pas du niveau de sécurité des services
numériques des clients qui seront portés par ces offres cloud."

### Accreditation

The homologation guide defines the accreditation decision as "un préalable à toute utilisation d'un
système d'information." It describes three levels (simplifié, intermédiaire, renforcé), chosen from
the criticality and the exposure of the system. Both ratings, and the level, are your decision. The
exposure scale matters when you compare the options: "faible : Le système d'information est ouvert
uniquement sur des réseaux maîtrisés (par exemple sur un intranet)." and "total : Le système
d'information est directement ouvert sur Internet". Option C publishes a URL on the Internet.

The guide names no file that an application supplier must hand over. Table 5 maps the pieces of the
accreditation file, with the row labels the guide prints, to the sections of this guide. Which piece
is required at which level is not established.

**Table 5.** Pieces of the accreditation file and the sections of this guide

| Piece of the file | Sections of this guide | Not provided |
|---|---|---|
| "Document d'accompagnement" | System summary; Flow matrix; Known gaps and residual risks | Volumes of your own data |
| "Dossier d'architecture technique" | Architecture; Flow matrix; Accounts, authentication, sessions and secrets; Container hardening | See table 6 |
| "Matrice de conformité" | Container hardening against ANSSI-FT-082 | Any other baseline, such as the 42 measures of the hygiene guide |
| "Analyse de risque" | Known gaps and residual risks, as input | The analysis itself |
| "Procédures d'exploitation" | Procedures | User management and incident handling |
| "Plan de maintien en condition opérationnelle" | Procedures (health check, backup); restart policies in Container hardening | The plan itself |
| "Plan de maintien en condition de sécurité" | Origin and integrity of images and dependencies; update and rollback procedures | A notification channel from the supplier |
| "Plan d'action" | Last column of the gaps table, as input | The plan itself |
| "Plan de résilience" | Backup and restore procedure | The plan itself; time to rebuild is not established |
| "Audits" | Tests and scans named in this guide | The repository holds no audit or penetration test report |
| "« Historique » du système d'information" | `CHANGELOG.md` | A release history: no release exists |

The ANSSI sheet "Les Essentiels – Architecture sécurisée de SI" lists the themes "à développer dans
un dossier d'architecture technique". Table 6 says where this guide addresses each theme.

**Table 6.** Themes of the technical architecture file and where this guide addresses them

| Theme, as printed | Where |
|---|---|
| "Contextes métier et réglementaire, nature et sensibilité des données et traitements" | System summary; this section. Sensitivity: left to the host |
| "Identification, authentification et gestion des droits d'accès" | Accounts, authentication, sessions and secrets |
| "Cloisonnement réseau, système et stockage" | Architecture; Container hardening |
| "Chiffrement des données en transit et au repos" | In transit: Architecture (TLS). At rest: not provided, nothing is encrypted by the shipped files |
| "Filtrage des flux" | Flow matrix. The filtering itself: left to the host |
| "Accès à distance (nomadisme numérique, tiers)" | Architecture, option C. Supplier access: none shipped |
| "Administration (dont la gestion des comptes à privilèges et DevSecOps)" | Accounts; Origin and integrity |
| "Maintien en condition de sécurité (MCS)" | Origin and integrity; Procedures |
| "Interconnexions (dont celle à Internet)" | Flow matrix |
| "Protection contre les codes malveillants" | Not provided |
| "Sécurité physique, contrôle d'accès et vidéoprotection" | Left to the host |
| "Continuité et reprise d'activité (dont les sauvegardes)" | Procedures (backup and restore) |
| "Supervision de sécurité (journalisation, détection, traitement des incidents)" | Logging. Detection and incident handling: not provided |

## Architecture

The architecture follows from one fact: the app holds the schedules and has no authentication of its
own. Each option is therefore defined by what stands between a browser and port 8501.

### Components and images

Table 7 is the component inventory. Digests are not copied here because Dependabot moves them: the `FROM` lines of each
Dockerfile are the reference.

**Table 7.** Components and images

| Component | Built from | Versions | Runs as | Content |
|---|---|---|---|---|
| App image `ghcr.io/xerscope/xerscope` (local tag `xerscope:latest`) | [`Dockerfile`](../Dockerfile): build on `ghcr.io/astral-sh/uv`, runtime on `gcr.io/distroless/cc-debian13:nonroot`, each pinned by digest | CPython 3.14 (minor only); Streamlit, pandas, plotly and pyarrow as locked in `uv.lock` | uid and gid 65532 | The interpreter, `/app/.venv`, an empty `/data`. No shell, no package manager (as the `Dockerfile` reads) |
| Caddy image `xerscope-caddy` (both nodes) | [`deploy/caddy/Dockerfile`](../deploy/caddy/Dockerfile) | Caddy 2.11.9, the `caddy-ratelimit` module at one commit, a config adapter of the project (no TLS session tickets) | 65532 | Caddy and the two modules |
| Tailscale image `xerscope-tailscale` (both nodes) | [`deploy/tailscale/Dockerfile`](../deploy/tailscale/Dockerfile): the release compiled again with a fixed Go and `golang.org/x/net` | Tailscale 1.106.6 | The base image's user (root), with no capability | Tailscale's own |
| oauth2-proxy image `xerscope-oauth2-proxy` | [`deploy/oauth2-proxy/Dockerfile`](../deploy/oauth2-proxy/Dockerfile), the same way | 7.15.6 | 65532 | One binary |
| Session store: the Valkey project's image `valkey/valkey` (Docker Hub), not built here | Pinned by digest in `deploy/compose.yaml` | 9.2.2 | 65532 | Valkey, a key and value store (BSD licence) |
| Pocket ID image `xerscope-pocket-id` | [`deploy/pocket-id/Dockerfile`](../deploy/pocket-id/Dockerfile): the release compiled again, with a patch that refuses PKCE `plain` and refresh tokens | 2.19.3 | 65532 | Pocket ID, the identity provider |
| Fonts | `src/xerscope/app/static/` | Hanken Grotesk, IBM Plex Sans and IBM Plex Mono, latin subsets | Served by the app | Four `.woff2` files and their licence texts |

The published images are built for one architecture, `linux/amd64`. The support periods and end-of-life dates of the
third-party components are not provided.

Browser-side content is limited by construction. Fonts come from the app, the Gantt's JavaScript and style sheet are
files of the package, and the policy `Caddyfile` sets lets the browser load from the site only.

### Networks and volumes

In option B, `compose.yaml` has no `networks:` key: Compose creates one project network for the single service, and the
only publication is `"127.0.0.1:8501:8501"`.

In option C, `deploy/compose.yaml` has no `ports:` key and declares four networks. `egress` is an ordinary bridge, for
the two Tailscale nodes (and each Caddy, which shares its node's network namespace). `internal` has no gateway: the app's
node, oauth2-proxy and the app. `identity` has no gateway either: the identity node, oauth2-proxy, Pocket ID and
`issuer-keys`. `sessions` has no gateway: oauth2-proxy and its session store. The identity node never shares a network with the app. `lexicon-init` has `network_mode: none`. On
two machines, [`deploy/compose.services.yaml`](../deploy/compose.services.yaml) publishes three ports: `internal` and `identity` then have a gateway, without address
translation, and the containers ask no outside DNS. Table 8
lists every mount of the two Compose files; the secrets of `deploy/secrets/` come on top, as Compose secrets under
`/run/secrets`.

**Table 8.** Mounts of the two Compose files

| File | Service | Mount | Mode |
|---|---|---|---|
| `compose.yaml` | `xerscope` | `./exports:/data` | Read-only |
| `deploy/compose.yaml` | `tailscale` | `tailscale-state:/var/lib/tailscale` (named volume) | Read-write |
| `deploy/compose.yaml` | `tailscale-auth` | `tailscale-auth-state:/var/lib/tailscale` (named volume) | Read-write |
| `deploy/compose.yaml` | `tailscale`, `tailscale-auth` | `./tailscale-serve.json:/config/serve.json` | Read-only |
| `deploy/compose.yaml` | `caddy` | `./Caddyfile:/etc/caddy/Caddyfile` | Read-only |
| `deploy/compose.yaml` | `caddy-auth` | `./Caddyfile.auth:/etc/caddy/Caddyfile` | Read-only |
| `deploy/compose.yaml` | `caddy` | `./caddy-data/app:/data` | Read-write |
| `deploy/compose.yaml` | `caddy-auth` | `./caddy-data/auth:/data` | Read-write |
| `deploy/compose.yaml` | `caddy`, `caddy-auth`, `oauth2-proxy`, `issuer-keys`, `sessions` | `./pki/ca.crt:/pki/ca.crt` | Read-only |
| `deploy/compose.yaml` | `sessions` | `./pki/sessions.crt:/pki/sessions.crt` | Read-only |
| `deploy/compose.yaml` | `sessions` | `./pki/sessions.key:/pki/sessions.key` | Read-only |
| `deploy/compose.yaml` | `xerscope` | `./pki/app.crt:/pki/app.crt` | Read-only |
| `deploy/compose.yaml` | `xerscope` | `./pki/app.key:/pki/app.key` | Read-only |
| `deploy/compose.yaml` | `oauth2-proxy` | `./pki/oauth2.crt:/pki/oauth2.crt` | Read-only |
| `deploy/compose.yaml` | `oauth2-proxy` | `./pki/oauth2.key:/pki/oauth2.key` | Read-only |
| `deploy/compose.yaml` | `pocket-id` | `./pki/idp.crt:/pki/idp.crt` | Read-only |
| `deploy/compose.yaml` | `pocket-id` | `./pki/idp.key:/pki/idp.key` | Read-only |
| `deploy/compose.yaml` | `xerscope`, `oauth2-proxy` | `./readers:/readers` | Read-only |
| `deploy/compose.yaml` | `pocket-id` | `${XERSCOPE_IDP_DATA:-./pocket-id-data}:/app/data` | Read-write |
| `deploy/compose.yaml` | `issuer-keys` | `./issuer_keys.py:/issuer_keys.py` | Read-only |
| `deploy/compose.yaml` | `issuer-keys` | `issuer-keys:/issuer` (named volume) | Read-write |
| `deploy/compose.yaml` | `xerscope` | `issuer-keys:/issuer` | Read-only |
| `deploy/compose.yaml` | `xerscope`, `lexicon-init` | `${XERSCOPE_EXPORTS:-../exports}:/data` | Read-only |
| `deploy/compose.yaml` | `xerscope`, `lexicon-init` | `${XERSCOPE_LEXICON_DIR:-./lexicon}:/lexicon` | Read-only |
| `deploy/compose.yaml` | `lexicon-init` | `${XERSCOPE_LEXICON_DIR:-./lexicon}/generated:/lexicon/generated` | Read-write |

### Option A: a workstation with uv

The planner runs the package from a checkout. With its default host, `xerscope app` binds
`localhost` and makes no outbound request at start. A WebSocket handshake whose `Origin` is neither
the request's host nor localhost makes Streamlit request `checkip.amazonaws.com` (port 80,
then 443), at most once per start of the app, to compare the origin with the machine's addresses. The request carries no schedule data,
and the handshake is refused. Nothing separates the app from the other processes of the workstation.
The folder field of the **Files** window reads any folder under one root:
`XERSCOPE_FOLDER_ROOT`, else the folder `XERSCOPE_DATA` names, else the home directory. A file there that is a
link to a file outside that root is refused. This option
suits one planner on one machine and gives you no central control.

### Option B: the local image on the host's loopback

The same app runs in a container with a read-only root filesystem, no capability and a read-only
exports folder. The port is published on the host's loopback, so the app is reachable from the host
itself and from nowhere else. There is no authentication. Memory and processes are capped (table 19).
The data is not locked: the upload field, the folder field (limited to `/data`) and the Debug page are
available. A comment in `compose.yaml` states the design choice: "Exposing it (e.g. "8501:8501") is
a deliberate choice; put authentication in front."

### Option C: the shipped remote stack

Option C is a public Internet entry point relayed by a third-party service, where each reader signs in with their own
passkey ([ADR-0031](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md)). A request for
`https://xerscope.<tailnet>.ts.net/<XERSCOPE_PATH>/` reaches Tailscale Funnel, which relays it to the `tailscale`
container. tailscaled forwards the TCP stream unopened ([`deploy/tailscale-serve.json`](../deploy/tailscale-serve.json))
to Caddy over loopback, behind a PROXY protocol header: TLS ends in Caddy, which gets the certificate of the public name
from Let's Encrypt and holds its key in `caddy-data/` ([ADR-0046](adr/0046-the-visitors-tls-ends-in-caddy.md)). Caddy
asks oauth2-proxy whether the visitor holds a session; without one, the visitor is sent to Pocket ID, which has a public
name of its own (`xerscope-auth.<tailnet>.ts.net`, a second node and a second Caddy) and asks for the passkey with its
PIN or biometric. Every hop from Caddy inwards is TLS with the certificates of [`deploy/pki.sh`](../deploy/pki.sh).

Both public names answer TLS 1.3 only, with no session ticket and an ECDSA P-384 key from their next issuance. A reader
needs a current browser: at the least Chrome 70, Edge 79, Firefox 63 or Safari 14 (iOS 12.2)
([caniuse](https://caniuse.com/tls1-3)).

That Tailscale cannot read the traffic rests on the configuration. tailscaled runs on your host, holds the node key and
receives all of port 443: a modified or reconfigured tailscaled could get its own certificate for the name and end the
TLS there. It would show in the public Certificate Transparency logs, which the daily check of
[deploy.md](deploy.md) §12 reads.

[`deploy/Caddyfile`](../deploy/Caddyfile) answers 404 to every path outside the prefix, before any sign-in: scanners find
every `*.ts.net` name in the certificate logs. Inside it, a rate limit comes first, then the sign-in, then the app. The
identity node answers 404 without its own secret entry. The app's service is locked (`XERSCOPE_DATA_LOCKED: "true"`):
no folder field, no `.xer` upload, no Debug page unless you ask for it. For the step-by-step on a Linux host, see the
[deployment guide](deploy.md); for who may do what, the keys, the logs and the limits, [security.md](security.md).

A sensitive organisation has to weigh this option against its own rules. No ANSSI or CNIL text cited in this guide
addresses third-party tunnelling or relay services by name. Table 9 pairs each property of the shipped stack that a
reviewer has to weigh with the nearest recommendation among the cited documents.

**Table 9.** Properties of option C and the nearest recommendations

| Property of the shipped stack | Nearest recommendation | Wording |
|---|---|---|
| The app is reachable from the Internet | ANSSI-PA-054, R40 "Ne pas exposer d'applications métiers directement sur Internet" | "Celles-ci ne doivent être accessibles qu'une fois le poste nomade connecté au VPN de l'entité." |
| Visitors' devices are not authenticated: no client certificate | ANSSI-PA-054, R40- "Dégradé À défaut - Authentifier les postes nomades avec une fonction dédiée en cas d'exposition d'applications métiers sur Internet" | "avec un serveur intermédiaire reverse-proxy et une configuration stricte reposant sur mTLS (mutual TLS)." The wording comes from the paragraph that introduces R40- |
| Inbound requests arrive over connections that the Tailscale containers open outward, since no port is published | ANSSI-PA-066, R4 "Rendre incontournable la passerelle Internet sécurisée" | "Tout système d'information nécessitant une interconnexion avec Internet doit être protégé par une passerelle Internet sécurisée" |
| The relay is operated by a third party. As shipped it forwards the visitor's TLS unopened: it sees the names, addresses, times and sizes. A modified or reconfigured tailscaled on the host could get its own certificate and read the traffic | ANSSI-PA-066, R15- "Évaluer rigoureusement les risques d'une offre non qualifiée par l'ANSSI pour les fonctions relais externalisées" | "l'analyse de risque doit être menée avec d'autant plus de rigueur et d'exhaustivité." |
| The reverse proxy, the web app and the relay's daemon run on one physical machine, on two virtual machines too | ANSSI-PA-066, p. 17, R11, R12 and R13 | See [security.md](security.md), "One physical machine" |

A reader can turn off **Anonymous exports** and download plain tables. The hosts and ports that the Tailscale containers
need are not established by the files, and no proxy variable is set.

### Option C on two virtual machines

The same stack can run on two virtual machines with a firewall between them
([ADR-0048](adr/0048-the-relay-and-the-services-on-two-machines.md)): the relay, which the Internet reaches (Tailscale and Caddy,
[`deploy/compose.relay.yaml`](../deploy/compose.relay.yaml)), and the services, with the exports, the accounts and the secrets
([`deploy/compose.services.yaml`](../deploy/compose.services.yaml)). `COMPOSE_FILE` in each machine's `.env` chooses the file. One machine stays the default.

Whoever takes the relay then has no secret of the services, no account and no export file. They still read what the connected readers read, may
use a login link or an administrator's session that passes through, and reach the app, oauth2-proxy and Pocket ID
directly. One server, one hypervisor and one firewall remain, and with them the gap with R11, R12 and R13 of ANSSI-PA-066
([security.md](security.md), "One physical machine").

The firewall is yours, and the project cannot test it. The [deployment guide](deploy.md) §13 gives the zones, the flows, the
checks to run on the real host, one of which is to turn the rule off and see the app become unreachable, and the move from one
machine to two and back.

### Option D: an internal server behind your own reverse proxy

Option D is not shipped and not tested. It is your own integration, and you test it. The repository
holds no Compose file for it, and `tests/test_docker.py` pins the Funnel layout of
`deploy/compose.yaml`.

Two shipped parts can be reused. The app image listens on `0.0.0.0:8501` inside its container, and what reaches it is
decided by the network it joins. The `xerscope` service definition of `deploy/compose.yaml` carries the
lock, the upload limits, the memory and process limits and the `internal` network; `lexicon-init` has memory and process
limits and no network (`network_mode: none`).

The `xerscope` service also sets `XERSCOPE_SIGN_IN: required`: it then shows no page unless the proxy passes the ID token
of an OpenID Connect sign-in that the app can check (`XERSCOPE_ISSUER`, `XERSCOPE_OIDC_CLIENT_ID`, the public keys of
`issuer-keys`, the readers file). Keep oauth2-proxy and its provider for that, or remove those lines and leave the sign-in
to your proxy alone: the app then has no authentication of its own. The two Caddyfiles and the Tailscale services are
written for Funnel: another entry point needs its own configuration.

Whatever reverse proxy stands in front, the app needs five things from it:

- WebSocket: the upgrade on `/_stcore/stream` passes.
- `Host` header: it reaches the app unchanged. Streamlit accepts the WebSocket when the host of the `Origin` header equals
  the request's `Host`. Otherwise it accepts only localhost, the server address, its own IP addresses or
  `server.corsAllowedOrigins`, which nothing sets. When `STREAMLIT_SERVER_ALLOWED_HOSTS` is set, it first refuses every
  `Host` outside that list: in front of option A or B, add the name that your readers type.
- Prefix: the app serves `/`. `STREAMLIT_SERVER_BASE_URL_PATH` is not set and a test forbids it, so a proxy that
  publishes the app under a prefix strips the prefix and keeps the trailing slash.
- TLS: in option C the app serves TLS itself (`STREAMLIT_SERVER_SSL_CERT_FILE`); without it, Streamlit does not mark its
  XSRF cookie `Secure`, so the proxy has to.
- Authentication: on an instance without it, `/_stcore/metrics` and `/_stcore/agent/openapi.json` answer 200 to anyone
  who reaches the port.

## Flow matrix

Every flow of each option is listed here, at run time and at install or update time. Ports are TCP.
A flow that no table lists is not needed by the shipped files. Two kinds of flow are implied and not
listed: the name resolution that precedes each named destination, and the hosts to which a registry
or a package index redirects a download.

### Flows of option A

Table 10 lists the flows of a workstation run.

**Table 10.** Flows of option A

| When | Source | Destination | Port, protocol | Opened by | Purpose |
|---|---|---|---|---|---|
| Run | Browser on the workstation | `127.0.0.1` | 8501 (`--port`), HTTP and WebSocket | The planner | Pages, uploads, downloads |
| Run | App | `checkip.amazonaws.com` | 80 HTTP, then 443 HTTPS | Streamlit | Only on a WebSocket handshake from a foreign origin, at most once per start of the app. No schedule data |
| Install, update | Workstation | The source repository on `github.com` | 443, HTTPS (git) | Administrator | Source tree. Whether an anonymous clone works is not established |
| Install, update | Workstation | `pypi.org`, `files.pythonhosted.org` | 443, HTTPS | `uv sync --locked` | The locked packages, checked against the sha256 hashes of `uv.lock` |
| Install | Workstation | uv's download source for a managed Python | Not established | uv | Only when no suitable Python is present: uv's behaviour |

### Flows of option B

Table 11 lists the flows of the local image.

**Table 11.** Flows of option B

| When | Source | Destination | Port, protocol | Opened by | Purpose |
|---|---|---|---|---|---|
| Run | Browser on the host | `127.0.0.1` of the host, then the container | 8501, HTTP and WebSocket | The planner | Pages, uploads, downloads |
| Run | Health check inside the container | `127.0.0.1` of the container | 8501, HTTP | Docker, every 30 s | `GET /_stcore/health` |
| Run, at each start | App container | `checkip.amazonaws.com` | 80 HTTP, then 443 HTTPS | Streamlit | Streamlit looks up the public address to print its `External URL` line. No schedule data. A failure changes nothing |
| Build | Docker host | `ghcr.io`, `gcr.io` | 443, HTTPS | `docker compose up -d --build` | The two base images |
| Build | Build container | Debian's archive, on the mirrors that the uv base image configures | Not established | `apt-get download` | The packages of `OS_FIXES` |
| Build | Build container | uv's download source for the managed CPython | Not established | `uv python install` | CPython 3.14 |
| Build | Build container | `pypi.org`, `files.pythonhosted.org` | 443, HTTPS | `uv sync --locked` | The locked packages |
| Build | Docker host | Docker Hub | 443, HTTPS | BuildKit | The frontend image named, by digest, on the `# syntax` line of the Dockerfile |

### Flows of option C

Table 12 lists the flows of the remote stack.

**Table 12.** Flows of option C

| When | Source | Destination | Port, protocol | Opened by | Purpose |
|---|---|---|---|---|---|
| Run | A reader's browser | Tailscale's public endpoint for `xerscope.<tailnet>.ts.net` and `xerscope-auth.<tailnet>.ts.net` | 443, HTTPS (TLS 1.3) | The reader | The app and the sign-in |
| Run | `tailscale`, `tailscale-auth` | Tailscale's services | Not established by the files | tailscaled, through `egress` | Control plane and relays |
| Run | Each tailscaled | Its Caddy, `127.0.0.1:8080` of the shared namespace | 8080, TCP (the reader's TLS, PROXY protocol) | tailscaled | Forwarded from Funnel, unopened |
| Run | Both Caddys | Let's Encrypt: `acme-v02.api.letsencrypt.org`, `acme-staging-v02.api.letsencrypt.org` | 443, HTTPS | Caddy, through `egress` | Certificate orders and renewals; the staging host after a failed order |
| Run | `caddy` | `oauth2:4443` on `internal` | 4443, HTTPS | Caddy | The session of each request, the sign-in pages |
| Run | `oauth2-proxy` | `sessions:6379` on `sessions` | 6379, TLS 1.3 | oauth2-proxy | The readers' sessions |
| Run | `caddy` | `app:8501` on `internal` | 8501, HTTPS and WebSocket | Caddy | Signed-in requests |
| Run | `caddy-auth`, `oauth2-proxy`, `issuer-keys` | `idp:1411` on `identity` | 1411, HTTPS | Each of them | The sign-in pages, the code exchange and the sign-out, the public keys |
| Run | Health check inside the app container | `localhost` of the container | 8501, HTTPS | Docker | `GET /_stcore/health` |
| Run, at each start | App container | `checkip.amazonaws.com` | 80, then 443 | Streamlit | Attempted, and without a route: `internal` has no gateway |
| Run, optional | The host | Your logs machine | 6514, RELP over TLS | rsyslog | Every log line ([deploy.md](deploy.md) §12) |
| Run, once a day, optional | The host | `api.certspotter.com` | 443, HTTPS | The certificate check | The certificates logged for the two public names |
| On demand | `lexicon-init` | None | None | None | `network_mode: none` |
| Install, update | Docker host | `ghcr.io`, or Docker Hub for its copy | 443, HTTPS | `docker compose pull` | The five images. A login is needed: the packages are private |
| Install, update | Docker host | Docker Hub | 443, HTTPS | `docker compose pull` | The session store's image (Valkey), whatever registry serves the five others. With `XERSCOPE_SESSIONS_IMAGE` on a mirror, the flow goes to the mirror instead |
| Install | Administrator's browser | Tailscale's admin console | 443, HTTPS | Administrator | Tailnet policy and two auth keys. Third-party service, not described by the files |

Nothing listens on the host in option C: the file has no `ports:` key and no host network.

On two virtual machines, the flows of table 12 change as follows ([deploy.md](deploy.md) §13):

- The calls to `app:8501`, `oauth2:4443` and, from `caddy-auth`, `idp:1411` go from the relay to the services machine, which publishes
  these three ports on its own address: TCP, HTTPS, from the relay's address only.
- The flows to Tailscale, Let's Encrypt and `api.certspotter.com` leave from the relay. The services machine needs the
  Internet for an update only: a rule opened by hand, then closed.
- Both machines send their logs and ask your time server; the relay asks your DNS, the services machine during an update only.

### Flows of option D

Option D has no shipped flow matrix. The app's side is fixed: one inbound flow to port 8501 (HTTP
and WebSocket) from your reverse proxy, the health check on the container's loopback, and the
start-up request to `checkip.amazonaws.com`.

### Blockable flows and operation without Internet access

At run time, every outbound flow of the app can be blocked on every option. A request to
`checkip.amazonaws.com` fails without consequence: Streamlit ignores the error. In option C, the
stack needs two kinds of outbound flow, both through `egress`: those of the two Tailscale containers,
which the files do not list, and outbound HTTPS (443) from each Caddy to Let's Encrypt:
`acme-v02.api.letsencrypt.org`, and `acme-staging-v02.api.letsencrypt.org`, which Caddy tries after a
failed order. Without this flow no certificate is issued at the first start, and none is renewed
later.

The app runs with no Internet access once its image is present. Building the image needs the
Internet (table 11), so option B runs offline once `xerscope:latest` exists on the host. Option C as
shipped does not run offline: its only way in is Tailscale Funnel.

## Accounts, authentication, sessions and secrets

This section lists every account, system user, secret and setting of the shipped files.

### Accounts and system users

Table 13 lists the accounts. Caddy's admin API is off (`admin off`): administration is access to the host, that is, to
the Docker service, the files of the deployment and the exports folder, and, in option C, Pocket ID's admin account. The
app has no role: every reader sees every export ([security.md](security.md), "Who may do what").

**Table 13.** Accounts and system users

| Account | Where | Rights | Notes |
|---|---|---|---|
| Readers (option C) | Pocket ID, one account each, listed by `sub` in `readers/emails.txt` | Every page of the app | A passkey with its PIN or biometric; removed one by one |
| Pocket ID administrator (option C) | Pocket ID, the first account | Adds and removes accounts, clients and API keys | A passkey; behind the identity node's secret entry |
| Container users | `65532` for the app, both Caddys, oauth2-proxy, the session store, Pocket ID and `issuer-keys` | The app reads the exports folder; `lexicon-init` writes `generated/` | The app's uid can be changed (`XERSCOPE_UID`) |
| Tailscale containers' user | No `user:` key | The image's default user (root), with no capability | |
| Host account that runs Docker | Your host | Docker's own | Left to the host |
| Tailnet administrator | Tailscale's admin console | Policy, keys, nodes | Third-party account, option C only |
| Supplier account | None | None | The supplier needs no remote access and the shipped files open none |

### Authentication and sessions

Options A and B have no authentication. In option C, a reader signs in with a passkey: Pocket ID requires the device's
PIN or biometric (two factors), e-mail is never a factor, sign-ups are off. oauth2-proxy runs the OpenID Connect
sign-in (code flow, PKCE S256, nonce) and keeps the session in a `__Host-` cookie; Caddy asks it on every request; the
app checks the ID token's signature itself and reads the readers file at every click and every HTTP request.

- A session lasts 8 hours at most, and ends after 30 minutes without an action.
- **Sign out** ends it, in every tab: the app refuses a copy of the cookie from then on.
- A reader sees their sign-ins on **My sessions** and, within 5 minutes of signing in, ends one or all others. Removing a reader's line locks them out at
  once, open pages included.
- Pocket ID's own session ends when it sends the reader back to the app.

What this does not close: a copy of the cookie of a session nobody signs out is good until it is 30 minutes idle or
8 hours old; after a sign-out by the typed address, only a page the copy had already opened lives on, by the same limits;
a copy of Pocket ID's cookie lives its 15 minutes ([ADR-0031](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md)). Each Caddy lets an address make 300 requests a
minute (`ipv6_prefix 64`), before any sign-in work, and Pocket ID 10 failed passkeys in a row, then 1 every 5 seconds. No
account is ever locked. Table 14 lists the browser-side protections and where each is set.

**Table 14.** Browser-side protections

| Protection | Value | Set by |
|---|---|---|
| XSRF protection | `enableXsrfProtection = true`, `enableCORS = true` | Packaged Streamlit settings, every option |
| Session cookie | `__Host-xerscope`: `Secure`, `HttpOnly`, `SameSite=Lax`. It is a ticket to a session the server holds: signing out ends every copy | oauth2-proxy and its session store, option C |
| XSRF cookie `_streamlit_xsrf` | `Path=/`, `SameSite=Lax`, no `HttpOnly` (the page's script reads it), `Secure` | Streamlit; `deploy/Caddyfile`, option C |
| Content and framing | A `Content-Security-Policy` that lets the browser load from the site only, `frame-ancestors 'self'` | `deploy/Caddyfile` |
| Cross-site | A sign-out started by another site and a WebSocket from another origin get 403 | `deploy/Caddyfile` |
| HSTS | `Strict-Transport-Security "max-age=31536000; includeSubDomains"` | `deploy/Caddyfile`, `deploy/Caddyfile.auth` |
| Other headers | `Referrer-Policy no-referrer`, `X-Content-Type-Options nosniff`, `Permissions-Policy`, no `Server` | Both Caddyfiles |
| Caching | `Cache-Control no-store` on `/`, `/index.html` and `/media/*` | `deploy/Caddyfile` |
| Table export | `disableDataExport = true`, `toolbarMode = "viewer"` | Packaged Streamlit settings |
| Error details | `STREAMLIT_CLIENT_SHOW_ERROR_DETAILS: none` | `deploy/compose.yaml` |

The headers of the Caddyfiles do not exist in options A and B, where the app answers directly and names itself in a
`server: uvicorn` header.

### Secrets

No default credential is shipped. [`deploy/.env.example`](../deploy/.env.example) holds placeholders only, and Compose
stops when a required value is missing. Table 15 lists the secrets; [security.md](security.md) gives each one's renewal
and what to do when it leaks.

**Table 15.** Secrets

| Secret | Where it lives | Notes |
|---|---|---|
| `TS_AUTHKEY`, `TS_AUTHKEY_AUTH` | `deploy/.env`; environment of the two Tailscale containers | Single use, read on the first start only; delete them afterwards |
| `cookie_secret` | `deploy/secrets/`, mode 600 | Signs oauth2-proxy's session cookie |
| `sessions_client`, `sessions_acl` | `deploy/secrets/`, mode 600 | The session store's password (`sh sessions.sh`), and its hash with the account's rights |
| `idp_encryption_key` | `deploy/secrets/` | Pocket ID's private keys at rest |
| `oidc_client_secret` | `deploy/secrets/` | oauth2-proxy to Pocket ID |
| `pki/*.key` | `deploy/pki/` | TLS between the containers, 397 days |
| Certificate keys and ACME accounts of the two public names | `deploy/caddy-data/` | Made by Caddy |
| Node identities | Volumes `tailscale-state`, `tailscale-auth-state` | Whoever holds one takes the name |
| `XERSCOPE_PATH`, `XERSCOPE_AUTH_PATH` | `deploy/.env`; environment of the two Caddys | Secret URL prefixes against scanners, not factors |
| Anonymisation key | Session memory | One per session |

`.gitignore` keeps these files out of git. Their protection is the permissions of the folder. The build context of the app
image is `pyproject.toml`, `uv.lock`, `README.md` and `src/` only, so the image holds no export and no secret.

### Settings read by the app

Table 16 lists the environment variables that the app's code reads.

**Table 16.** Environment variables that the app reads

| Variable | Default | Effect |
|---|---|---|
| `XERSCOPE_DATA` | Unset; `/data` in the image | Folder of the `.xer` files. Set by `xerscope app --data` |
| `XERSCOPE_BASELINE` | Unset | A separate baseline file. Set by `--baseline`. A commented line in both Compose files |
| `XERSCOPE_STANDARDS` | Unset; `/data` in option C | Folder of your own standards (`*.toml`), read at each page draw. Set by `--standards` |
| `XERSCOPE_FOLDER_ROOT` | Unset | Root under which a typed folder is read; else `XERSCOPE_DATA`, else the home directory |
| `XERSCOPE_DATA_LOCKED` | Unset; `"false"` in option B, `"true"` in option C; `xerscope app` sets `true` when unset and `--host` is not this computer | With any value but empty, `0`, `false`, `no` or `off` (any case, spaces aside): no folder field, no `.xer` or baseline upload, no Debug page |
| `XERSCOPE_SIGN_IN` | Unset; `required` in option C | `required`: no page without a reader named by the sign-in proxy. Any other value, or a reader named while it is unset: no page at all |
| `XERSCOPE_READERS` | Unset; `/readers/emails.txt` in option C | The readers file, one reader's `sub` (the identity provider's account identifier) per line, checked at each interaction and HTTP request when the sign-in is required ([deploy.md](deploy.md) §3) |
| `XERSCOPE_ISSUER`, `XERSCOPE_OIDC_CLIENT_ID` | Unset; in option C `https://<XERSCOPE_AUTH_HOST>` and the value of `deploy/.env` | Whose ID tokens the app accepts, and for which client. Without both, every token is refused |
| `XERSCOPE_ISSUER_KEYS` | Unset; `/issuer/jwks.json` in option C | File of the public keys that the ID token is checked with |
| `XERSCOPE_PATH` | Unset; the value of `deploy/.env` in option C | The secret URL prefix, from which the app builds its **Sign out** link. With the sign-in, give a non-empty prefix: without one the link is wrong |
| `XERSCOPE_STARTED` | Set by `xerscope app` | Time the app started. A sign-in older than it is refused |
| `XERSCOPE_DEBUG_PAGE` | Unset | With `1`, `true` or `yes`: the Debug page on a locked instance, "to whoever holds the URL". Its runtime block stays hidden |
| `XERSCOPE_LOAD_WORKERS` | `2`; `1` in option C | Number of reading processes, never more than one per core |
| `XERSCOPE_LEXICON` | Unset; `/lexicon` in option C | Lexicon folder of the **Ask the schedule** field. Unset: no lexicon folder is read |
| `XERSCOPE_SYNC_LOAD`, `XERSCOPE_STRICT_READINGS` | Unset | Used by the tests only |

The command `xerscope app` also takes `--host` (default `localhost`; its help says that `0.0.0.0`
"exposes your schedules to the network") and `--port` (default 8501).

`STREAMLIT_SERVER_ALLOWED_HOSTS` lists the host names under which Streamlit accepts the WebSocket of a page, separated
by spaces, without a port. It stops DNS rebinding: a web page whose name is made to resolve to `127.0.0.1` would
otherwise count as the app's own origin and could read the schedules. With `--host` at `localhost`, `127.0.0.1` or
`::1`, `xerscope app` sets it to `localhost 127.0.0.1 ::1` unless the variable is already set. A value you set replaces
these three names: keep in it those still used. The variable wins over the file `~/.streamlit/config.toml`: a
`server.allowedHosts` list written there no longer counts, so put its names in the variable. `compose.yaml` sets the
same list: if you publish the port of option B beyond the loopback, add the host names or the address that your readers
type, or their pages never connect. With any other `--host` nothing sets it, and Streamlit accepts every name unless
`config.toml` holds a list: set it to the names that your readers type. It does not cover Streamlit's plain HTTP routes,
which answer under any name.

The packaged Streamlit settings add `maxUploadSize = 200` (MB per file), which option C lowers with
`STREAMLIT_SERVER_MAX_UPLOAD_SIZE: "1"` and `STREAMLIT_SERVER_MAX_WIDGET_STATE_SIZE: "1"`. A further
variable, `XERSCOPE_MPXJ_CPM_JAR`, serves the `crosscheck` command only, which cannot run in the
image.

### Settings of option C

Table 17 lists the variables that `deploy/compose.yaml` reads from `deploy/.env`.

**Table 17.** Variables that `deploy/compose.yaml` reads from `deploy/.env`

| Variable | Default | Effect |
|---|---|---|
| `TS_AUTHKEY`, `TS_AUTHKEY_AUTH`, `XERSCOPE_PATH`, `XERSCOPE_AUTH_PATH` | See table 15 | Secrets |
| `XERSCOPE_HOST`, `XERSCOPE_AUTH_HOST` | None: required | The two public names. Passkeys are bound to the second: never rename it |
| `XERSCOPE_OIDC_CLIENT_ID` | None: required | The client created in Pocket ID |
| `XERSCOPE_EXPORTS` | `../exports` | Host folder mounted read-only on `/data` |
| `XERSCOPE_UID`, `XERSCOPE_GID` | `65532` | Account of the `xerscope` and `lexicon-init` containers |
| `XERSCOPE_IMAGE`, `XERSCOPE_CADDY_IMAGE`, `XERSCOPE_TAILSCALE_IMAGE`, `XERSCOPE_OAUTH2_PROXY_IMAGE`, `XERSCOPE_POCKET_ID_IMAGE` | `ghcr.io/xerscope/...:latest` | The five images |
| `XERSCOPE_SESSIONS_IMAGE` | `docker.io/valkey/valkey`, by digest | The session store: set it for a mirror of the same image |
| `XERSCOPE_MEM_LIMIT` | `2g` | Memory limit of `xerscope` and of `lexicon-init` |
| `XERSCOPE_LOAD_WORKERS` | `1` | See table 16 |
| `XERSCOPE_LEXICON_DIR` | `./lexicon` | Host folder mounted on `/lexicon`. The mounts are unconditional |
| `XERSCOPE_IDP_DATA` | `./pocket-id-data` | Pocket ID's accounts and passkeys |
| `XERSCOPE_DEBUG_PAGE` | Empty | See table 16 |
| `COMPOSE_FILE`, `XERSCOPE_SERVICES_ADDRESS`, `XERSCOPE_RELAY_ADDRESS` | Not set: one machine | On two machines: the file of this machine, and the two addresses ([deploy.md](deploy.md) §13) |

A baseline file named by `XERSCOPE_BASELINE` (a commented line of `deploy/compose.yaml`), the node names and the rate
limit (`events` in the Caddyfiles) are not reachable from `.env`.

## Container hardening against ANSSI-FT-082

This section compares the two Compose files with "Recommandations de sécurité relatives aux
déploiements de conteneur Docker" (ANSSI-FT-082, Version 1.0, 23/09/2020), recommendation by
recommendation. The document states that "ces recommandations n'ont pas de caractère normatif". It
was written against Docker "18.09.3", and it does not mention Docker Compose: the Compose keys named
here are the counterparts of the `docker run` options it prints.

### Recommendation by recommendation

Table 18 gives the position of each file. The titles are the document's.

**Table 18.** Position of the two Compose files against ANSSI-FT-082

| Recommendation | `compose.yaml` (option B) | `deploy/compose.yaml` (option C) |
|---|---|---|
| R1 "Isoler les systèmes sensibles de fichiers de l'hôte" | Met: no `privileged:` key; the only mount is `./exports:/data:ro` | Met: no `privileged:` key; no mount of `/`, `/dev`, `/proc`, `/sys` or the Docker socket (table 8) |
| R2 "Restreindre l'accès aux périphériques de l'hôte" | Not applicable: no `devices:` key | Not applicable: no `devices:` key; `TS_USERSPACE: "true"` needs no TUN device |
| R3 "Interdire la connexion du conteneur au réseau bridge docker0" | Left to the host (Docker service). The service joins the project network that Compose creates | Left to the host. Every service names its networks, `network_mode: service:...` or `network_mode: none` |
| R4 "Isoler l'interface réseau de l'hôte" | Met: no `network_mode: host` | Met: no host network (pinned by `tests/test_docker.py`) |
| R5 "Créer un réseau dédié pour chaque connexion" | Met by Compose's default: no `networks:` key, so one project network serves the one service and its one published port | Partly met: `egress`, `internal`, `identity` and `sessions` are dedicated, but each Caddy shares the network namespace of its Tailscale node |
| R6 "Dédier des namespaces PID, IPC et UTS pour chaque conteneur" | Met: no `pid:`, `ipc:` or `uts:` key | Met: no `pid:`, `ipc:` or `uts:` key |
| R7 "Dédier un namespace USER ID pour chaque conteneur" | Left to the host (Docker service) | Left to the host; the uid that reads the exports folder changes under a remap |
| R7+ "Restreindre la création des Namespace USER ID à l'utilisateur root" | Left to the host (kernel setting) | Left to the host |
| R7- "Restreindre le partage du Namespace USER ID de l'hôte" | Not applicable: no `userns_mode:` key | Not applicable: no `userns_mode:` key |
| R8 "Interdire l'utilisation des capabilities" | Met: `cap_drop: [ALL]` | Met: `cap_drop: [ALL]` on every service, nothing added back |
| R8- "Limiter l'utilisation des capabilities" | Not applicable | Not applicable |
| R9 "Dédier les Control groups pour chaque conteneur" | Met: no `cgroup_parent:` key | Met: no `cgroup_parent:` key |
| R10 "Limiter l'utilisation de la mémoire de l'hôte pour chaque conteneur" | Met: `mem_limit: ${XERSCOPE_MEM_LIMIT:-2g}`, `memswap_limit` equal to it (no swap) | Met: `mem_limit` on every service, `memswap_limit` equal to it (no swap) |
| R11 "Limiter l'utilisation du CPU de l'hôte pour chaque conteneur" | Partly met: `cpu_shares: 512`, a weight that acts when the host is short of CPU. No quota: Docker refuses to start a container with one on a kernel without CFS bandwidth control | Partly met: `cpu_shares` on every service, the app's (512) below the sign-in's (1024). No quota, for the same reason |
| R12 "Restreindre en lecture le système de fichiers racine de chaque conteneur" | Met: `read_only: true` | Met: `read_only: true` on every service |
| R12- "Limiter l'écriture de l'espace de stockage de chaque conteneur" | Not applicable: R12 is met | Not applicable |
| R12- - "Limiter l'écriture de l'espace de stockage de l'ensemble des conteneurs" | Not applicable | Not applicable |
| R13 "Créer un système de stockage pour les données non persistantes" | Met: tmpfs on `/tmp` (`mode=1777,size=256m`) and `/home/nonroot` (`mode=700,size=16m`), owned by 65532 | Met: each tmpfs has a size and a mode |
| R14 "Créer un système de stockage pour les données persistantes ou partagées" | Met for the read-only part: `./exports:/data:ro`. No writable mount | Partly met: read-only mounts carry `:ro`. The writable ones (the three volumes, `caddy-data/`, `pocket-id-data/`, `generated/`) carry no size limit |
| R15 "Restreindre l'accès aux répertoires et aux fichiers sensibles" | Met by the mount list. File permissions: left to the host | Met by the mount list and by each account. Permissions on `deploy/.env`, `secrets/`, the exports and the lexicon folder: left to the host |
| R16 "Exporter les journaux avec Docker" | Left to the host (Docker service). No `logging:` key | Left to the host. No `logging:` key: the log driver is the Docker service's, set to journald when a logs machine is set up ([deploy.md](deploy.md) §12) |
| R16- "Exporter les journaux depuis l'intérieur du conteneur" | Not met: no exporter in the image | Not met: no exporter in any container |

The two Compose files also set `security_opt: ["no-new-privileges:true"]` on every service, and the
app image runs as a non-root user. ANSSI-FT-082 does not mention those two points, process limits or
health checks, and it leaves images out of its scope, so the table does not rate them.

The hardening of `compose.yaml` and of `deploy/compose.yaml` applies to containers started by
Compose. A plain `docker run` of the image has none of it.

### Resource limits and storage per service

Table 19 lists the limits that each service carries.

**Table 19.** Resource limits and storage per service

| Service | Memory | Processes | CPU | tmpfs | Restart | Health check |
|---|---|---|---|---|---|---|
| `xerscope` (option B) | `${XERSCOPE_MEM_LIMIT:-2g}` | `pids_limit: 256` | `cpu_shares: 512` | `/tmp` (`size=256m`), `/home/nonroot` (`size=16m`) | `unless-stopped` | The image's |
| `xerscope` (option C) | `${XERSCOPE_MEM_LIMIT:-2g}` | `pids_limit: 256` | `cpu_shares: 512` | The same | `unless-stopped` | Its own, over TLS |
| `tailscale`, `tailscale-auth` | `256m` | `128` | `1024` | `/tmp`, `/var/run/tailscale` | `unless-stopped` | None |
| `caddy`, `caddy-auth` | `256m` | `128` | `1024` | `/tmp`, `/config`, `size=16m` each | `unless-stopped` | None |
| `oauth2-proxy` | `128m` | `64` | `1024` | None | `unless-stopped` | None |
| `sessions` | `128m` | `32` | `1024` | `/data` (`size=1m`) | `unless-stopped` | None |
| `pocket-id` | `256m` | `128` | `1024` | `/tmp` (`size=16m`) | `unless-stopped` | None |
| `issuer-keys` | `128m` | `32` | `256` | None | `on-failure:5`; runs once at each start of the stack, not at a reboot | Disabled |
| `lexicon-init` | `${XERSCOPE_MEM_LIMIT:-2g}` | `64` | `256` | None | `"no"` | Disabled |

The image's health check is
`HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3`, a request to
`http://127.0.0.1:8501/_stcore/health` made with the image's Python. `depends_on` waits for a service to be started, not
healthy.

The header of `deploy/compose.yaml` states that on a kernel without the memory and process cgroups,
Docker drops the limit with a warning and the stack still starts. Its comments give one sizing
figure, about 1 GB of memory for a parsed 40 MB export. The project's tests do not measure that
figure. The number of simultaneous sessions that fit under the limit is not established. Each
session holds its own parsed files. The app is one container with no replica: a restart empties the
sessions' memory, and planners read their files again.

### What stays with the host and the Docker service

ANSSI-FT-082 leaves two subjects out of its scope: "le Docker daemon et la gestion des images Docker
sont hors périmètre de l'étude." It also names residual risks that no Compose file removes. The
first is the daemon's own rights: "les processus Docker Community Edition (CE) s'exécutent avec les
droits de l'utilisateur root (UID=0)." The second is the host: "Un durcissement du système et des
services Docker conformément au guide « Recommandations de configuration d'un système GNU/Linux »
[1] publié par l'ANSSI doit être réalisé". That guide, ANSSI-BP-028, defines four levels (minimal,
intermédiaire, renforcé, élevé), and the level is your choice.

The following settings belong to the host: the default bridge (R3), user namespace remapping (R7,
R7+), the log driver (R16), and security modules. Neither Compose file sets a seccomp, AppArmor or
SELinux option, so the Docker service's defaults apply. The files state no minimum Docker or Compose
version. The `Dockerfile` needs BuildKit.

## Origin and integrity of images and dependencies

This section states where each artefact comes from and what can be verified. ANSSI-FT-082 does not
cover images. The nearest rule among the cited documents is general: "Seuls les dépôts internes à
l'organisation ou officiels (de la distribution ou de d'un éditeur) doivent être utilisés."
(ANSSI-BP-028, R59).

### Registries and tags

The workflow [`image.yml`](../.github/workflows/image.yml) publishes five images under `ghcr.io/xerscope/`: `xerscope`,
`xerscope-caddy`, `xerscope-tailscale`, `xerscope-oauth2-proxy` and `xerscope-pocket-id`. It runs only as the last job
(`publish`) of the `tests` workflow, on a push to `main` or of a `v*` tag. It runs only when eight
jobs succeeded: `lint`, `oracle-report`, `test`, `fitness`, `audit`, `crosscheck`, `container` and
`deploy`. The job names the GitHub environment `publish`: a required reviewer set on it, a setting that the files
do not show, makes each publication wait for an approval. Table 20 lists the tag rules.

**Table 20.** Tag rules of the published images

| Tag | Rule | Notes |
|---|---|---|
| `latest` | `type=raw,value=latest,enable={{is_default_branch}}` | Moves with `main`, and to a release tag `vX.Y.Z` (the action's `latest=auto`: no `flavor` is set), not to a pre-release such as `vX.Y.Z-rc.1`. A release cut from an older commit takes it back until the next push to `main` |
| `X.Y.Z` | `type=semver,pattern={{version}}` on a git tag `vX.Y.Z` | No such tag exists: no release has been cut. The job stops on a tag whose commit is not on `main` |
| `sha-<short>` | `type=sha` | Every build |

The supplier keeps the five packages private: a host pulls them after `docker login ghcr.io` with a token
that has `read:packages` only ([deploy.md](deploy.md) §2). A copy goes to Docker Hub only when the workflow's secret `DOCKERHUB_TOKEN` and variable
`DOCKERHUB_IMAGE_OWNER` are set.

In `deploy/compose.yaml`, the references of the five images are variables (table 17), so a reference to an internal
registry needs no edit of the file. `deploy/.env.example` documents the pinned form `tag@sha256:<digest>`. For the steps,
see [Import the images into an internal registry](#import-the-images-into-an-internal-registry) in this guide.

### Provenance, SBOM and attestation

The build step sets `provenance: mode=max` and `sbom: true`. A second step,
`actions/attest-build-provenance`, attests the pushed digest with
`subject-name: ghcr.io/xerscope/<image>` and `push-to-registry: true`. The images carry no cosign
signature: no workflow has a cosign step. What the SBOM lists is not established.

The verification commands are recorded in the workflow and in the remote deployment guide. No job
of the project runs them. The first verifies the attestation; the two others print the provenance
and the SBOM:

```bash
gh attestation verify oci://ghcr.io/xerscope/IMAGE_NAME@sha256:IMAGE_DIGEST --repo Xerscope/Xerscope --signer-workflow Xerscope/Xerscope/.github/workflows/image.yml
docker buildx imagetools inspect ghcr.io/xerscope/IMAGE_NAME@sha256:IMAGE_DIGEST --format '{{json .Provenance}}'
docker buildx imagetools inspect ghcr.io/xerscope/IMAGE_NAME@sha256:IMAGE_DIGEST --format '{{json .SBOM}}'
```

`IMAGE_NAME` is one of the five, and `IMAGE_DIGEST` is the digest of the image, 64
hexadecimal characters. Whether the attestation verifies against a Docker Hub copy is not
established.

### Sources that a build draws on

Table 21 lists the upstream sources of a build from source and how each is pinned.

**Table 21.** Upstream sources of a build

| Source | Used for | Pinning |
|---|---|---|
| `ghcr.io/astral-sh/uv`, `gcr.io/distroless/cc-debian13` | Build and runtime stages of the app image | Tag and digest |
| Debian archive | `OS_FIXES`, empty at this date | `package=version` |
| uv's managed CPython | The interpreter | The minor version only |
| PyPI | The Python dependencies | Exact versions and sha256 hashes in `uv.lock`; `uv sync --locked` |
| `caddy`, `tailscale`, `golang`, `oauth2-proxy`, `pocket-id`, `vite-plus` base images | The four other images | Tag and digest |
| Go modules and the pages of Pocket ID | The compiled releases, `caddy-ratelimit` | One version or commit each, checked against Go's checksum database or the release's lock file; each build fails unless the binary records the expected versions |

The patch level of CPython is not pinned, so two builds of the same commit can differ, and the
reproducibility of the images is not established. The local image is built by `build: .` in
`compose.yaml`, which offers no setting to use a published image instead.

### Scans and updates in CI

Table 22 lists the checks that run in the supplier's pipeline. They do not cover your deployment.

**Table 22.** Checks in the supplier's pipeline

| Check | Scope | When | Blocking |
|---|---|---|---|
| Trivy (`.github/trivy/scan.sh`) | App image built from the commit | Job `container` | A HIGH or CRITICAL finding that has a fix fails the job and blocks the publication. A finding without a fix is listed only |
| Trivy | The four other images and the session store's | Job `deploy`, every event | Same rule; no exception file |
| Trivy | The five published `latest` images and the session store's pinned one | [`scanner.yml`](../.github/workflows/scanner.yml), every day | Does not gate a publication |
| `pip-audit@2.10.1` (OSV and PyPI), `bandit@1.9.4 -r src -ll` | Locked dependencies, source | Job `audit`, every run of `tests` | Blocks the publication |
| CodeQL, `security-and-quality` queries | Python sources | Push and pull request to `main`, Mondays at 05:17 UTC | Separate workflow |
| Dependabot | Python, Actions, Docker, Compose | Weekly (daily for the Trivy image), seven-day cooldown | Proposes updates |

Every action of the workflows is pinned by commit SHA. The versions compiled from source and the `caddy-ratelimit`
commit are bumped by hand. Nothing in either stack updates itself.

### Supplier commitments

[`SECURITY.md`](../SECURITY.md) states four things. The supported versions are "the `main` branch
and the latest published image". A vulnerability is reported through GitHub's private vulnerability
reporting on the repository. The reporter can "Expect an acknowledgement within a week." A table
gives the time to fix for each severity. It defines no channel that announces a fix and no
end-of-support date. Those two commitments are not provided, and the repository holds no document that can be annexed to a contract as a
security assurance plan.

## Procedures

Each procedure names its option. Run the Docker commands from the folder that holds the Compose
file. For the meaning of a variable, see [Settings read by the app](#settings-read-by-the-app) and
[Settings of option C](#settings-of-option-c) in this guide.

### Install and start option A

To run the app on a workstation, you need uv and a copy of the source tree.

1. In the root of the source tree, install the locked dependencies:

   ```bash
   uv sync --locked
   ```

2. Start the app on your exports folder:

   ```bash
   uv run xerscope app --data EXPORTS_FOLDER
   ```

   Replace `EXPORTS_FOLDER` with the folder that holds the `.xer` files. The terminal prints
   `You can now view your Streamlit app in your browser.` and `URL: http://localhost:8501`.
3. Open `http://localhost:8501` in a browser on the same workstation. The sidebar shows
   **Files · none read** until a planner picks the files.

### Install and start option B

To run the local image, you need Docker with Compose and BuildKit, and Internet access for the
build.

1. In the root of the source tree, create the exports folder:

   ```bash
   mkdir -p exports
   ```

2. Copy your `.xer` files into `exports/`. The files must be readable by uid 65532.
3. Build the image and start the container:

   ```bash
   docker compose up -d --build
   ```

   Compose builds `xerscope:latest` and starts the service `xerscope`.
4. Open `http://localhost:8501` in a browser on the host.

### Install and start option C

To run the remote stack, you need Docker with Compose, `openssl`, a tailnet whose policy grants Funnel to `tag:xerscope`,
two auth keys with that tag, a `docker login ghcr.io` that can read the five images (they are private), and access to the session store's image on Docker Hub. Follow the [deployment guide](deploy.md), in this order:
§4 (the files on the host), §5 (the exports folder and the app's account), §3 (the internal CA with `sh pki.sh <app-uid>`, the `caddy-data/` folders, the files of `secrets/` with `sh sessions.sh`, the readers
file, Pocket ID's folder, the two keys), §6 (`.env` and the first start), then §3 again for
the administrator's passkey, the client of oauth2-proxy and the readers. Then:

1. Check that the settings are complete:

   ```bash
   docker compose config --quiet
   ```

2. Read the state of Funnel on both nodes:

   ```bash
   docker compose exec tailscale tailscale funnel status
   docker compose exec tailscale-auth tailscale funnel status
   ```

3. Open `https://xerscope.<tailnet>.ts.net/<XERSCOPE_PATH>/`, with the trailing slash. The browser asks for your passkey.
4. Set up the logs machine and the daily certificate check ([deploy.md](deploy.md) §12), if you keep them.

### Stop the app or change a setting

To stop option B or C, run `docker compose down`. In option C the volumes stay, so the two nodes keep their
identities; every reader signs in again. To stop option A, press `Ctrl+C` in the terminal: Streamlit prints
`Stopping...`; on Windows, Python then prints a traceback that ends with `KeyboardInterrupt`.

To change a setting of option C, edit `deploy/.env`, then run `docker compose up -d` again: Compose recreates the services
whose configuration changed. After the change of a mounted file, a secret or a certificate, run
`docker compose up -d --force-recreate`. After a change of `XERSCOPE_PATH`, correct the callback URL in Pocket ID too.

### Check the health

To check option A or B, request the health route from the host:

```bash
curl -fsS http://127.0.0.1:8501/_stcore/health
```

The command prints `ok`. In option C no port is published: run `docker compose ps -a` and read the
health state of the `xerscope` service. The other services have no health check; `issuer-keys` shows `exited (0)`, its
normal state.

### Update and roll back

Nothing updates itself. To update option A, update the source tree, run `uv sync --locked` and
restart the app. To update option B, update the source tree and run `docker compose up -d --build`
again. To update option C, follow these steps in the `deploy` folder.

1. Copy the five image lines of `.env` to a safe place. They are your way back.
2. In `.env`, set the five lines to the build to run, pinned by digest, in the form
   `ghcr.io/xerscope/xerscope:IMAGE_TAG@sha256:IMAGE_DIGEST`.
3. Copy the changed files of `deploy/` over yours (the Compose files, both Caddyfiles, `tailscale-serve.json`,
   `issuer_keys.py`, `pki.sh`, `sessions.sh`, `logs/`), and add to `.env` any variable that `.env.example` gained. Read
   [`CHANGELOG.md`](../CHANGELOG.md) for what an update asks on the host: a stack without the session store also needs
   `sh sessions.sh` and `sh pki.sh <app-uid>` ([deploy.md](deploy.md) §7).
4. Pull the images, then recreate the containers. A plain `docker compose up -d` keeps a container whose mounted file
   alone changed:

   ```bash
   docker compose pull
   docker compose up -d --force-recreate
   ```

To roll back, restore the lines and the files of steps 1 and 3 and run `docker compose up -d --force-recreate`. A change of Pocket
ID's major version needs its database restored from before the update.

### Import the images into an internal registry

If your host must not pull from public registries, copy the images from a machine that can. These
are standard Docker commands.

1. On the machine with access, copy the app image to your registry:

   ```bash
   docker pull ghcr.io/xerscope/xerscope@sha256:IMAGE_DIGEST
   docker tag ghcr.io/xerscope/xerscope@sha256:IMAGE_DIGEST REGISTRY_HOST/xerscope/xerscope:IMAGE_TAG
   docker push REGISTRY_HOST/xerscope/xerscope:IMAGE_TAG
   ```

   Replace the following:

   - `IMAGE_DIGEST`: the digest of the image that you verified
   - `REGISTRY_HOST`: the host name of your registry
   - `IMAGE_TAG`: the tag that you give the copy

2. Repeat step 1 for `xerscope-caddy`, `xerscope-tailscale`, `xerscope-oauth2-proxy`, `xerscope-pocket-id` and the
   session store's image.
3. In `deploy/.env`, set the six image variables (table 17) to the references in your registry.

If the host reaches no registry, write each image to a file with `docker save`, carry the file, and
load it with `docker load`.

### Back up and restore

The app stores no schedule: for options A and B, back up your exports folder. For option C, follow these steps, to
storage that protects secrets (encrypted):

1. Copy `deploy/.env`, and `compose.yaml`, both Caddyfiles and `tailscale-serve.json` if you changed them.
2. As root, keeping owners and modes (`cp -a`), copy `secrets/`, `readers/`, `pocket-id-data/` (stop `pocket-id` first) and
   `caddy-data/`. `pki/` can be made again with `pki.sh`. Without `pocket-id-data/` every reader enrols again; without
   `secrets/idp_encryption_key` it cannot be read; without `caddy-data/` a restore orders new certificates, and Let's
   Encrypt gives 5 per name per 7 days.
3. Copy the lexicon folder, and back up the exports folder with your own tools. The logs machine has its own backup.

To restore, put the files and folders back and run `sh pki.sh <app-uid>`. If a Tailscale volume is lost, that node
starts as another one: in the console, remove the old node first, and set the node's auth key to a fresh one. While the
old node is there, the new one is named with `-1` and keeps that name ([deploy.md](deploy.md) §11). Then start the stack.

### Remove the application

To remove option C and its data, follow these steps in the `deploy` folder, on each machine if there are two.

1. Stop the stack and delete its volumes:

   ```bash
   docker compose down --volumes
   ```

   Docker removes the containers, the four networks and the volumes `tailscale-state`, `tailscale-auth-state` and
   `issuer-keys`.
2. Delete `.env`, `secrets/`, `pki/`, `readers/` and `pocket-id-data/`, which hold the secrets and the readers' data.
3. Delete the lexicon folder. Its files hold words taken from the exports. A host that ran a version
   from before [ADR-0042](adr/0042-ask-proposes-filters-the-reader-picks.md) may also hold `suggested/`
   there, with words that visitors clicked.
4. Remove the six images from the host with `docker image rm`.
5. In Tailscale's admin console, remove both nodes and revoke the keys.
6. Delete or archive the exports folder according to your own rules.
7. As root, delete `caddy-data/`, which holds the private keys of the two public names, and every backup.
8. On the host, delete `/etc/cron.d/xerscope-certificates`, `/usr/local/sbin/xerscope-certificates` and
   `/etc/rsyslog.d/90-xerscope-send.conf` with its certificates.
9. Delete the logs machine. If you keep it, delete on it `/etc/cron.d/xerscope-silence`,
   `/usr/local/sbin/xerscope-silence` and `/etc/rsyslog.d/90-xerscope-receive.conf`, or it mails every day that the
   certificate check gives no news; then delete `/var/log/xerscope` according to your own rules.

To remove option B, run `docker compose down`, remove the image `xerscope:latest`, and handle the
`exports` folder. To remove option A, delete the source tree with its `.venv` folder.

## Logging

This section states what each component writes. The logs machine keeps lines 90 days, as Pocket ID keeps its audit log;
nothing sets a period for the logs on the host.

### What each component writes

Table 23 lists the log output per component. Every container writes to its standard output, and the
Docker service keeps the lines with its default driver.

**Table 23.** Log output per component

| Component | Lines | Fields and filters |
|---|---|---|
| App (xerscope's own code) | In option C: a sign-in first seen, a refusal and its reason, sessions ended | The reader's `sub` and sign-in time; no token |
| App (Streamlit) | Start banner (`You can now view your Streamlit app in your browser.` and the URL lines), warnings, tracebacks of uncaught errors | Whether a traceback quotes a file name or a value is not established. In option C, tracebacks go to the log and not to the page |
| Both Caddys, access log | One line per request | Path, status and visitor's IP are kept; prefixes, codes, tokens, the session id, one-time sign-in codes and download names are masked or deleted |
| Both Caddys, default logger | Proxy errors, certificate orders and failures | The same masks |
| Pocket ID | Its audit log (90 days); warnings | Each sign-in and passkey change: email, address, browser |
| oauth2-proxy | Each sign-in, accepted or refused; errors. Its request log is off | `sub`, user name, address |
| Certificate check (optional) | One line a day | `ok`, `problem` or `could not look` |
| tailscaled | Its own lines | `TS_NO_LOGS_NO_SUPPORT: "true"` is set so that no diagnostic log is sent to Tailscale. Content not established |
| `lexicon-init` | Counts, source column names, and the folder path in one error message | No export name and no word. `generated/report.txt` names the files it skipped |

The CI job `deploy` fails when a secret prefix, code or state reaches any container's log.

### What is not logged or configured

No component records which files or pages a reader opened, or what they downloaded. Options A and B have no access log at
all.

Neither the `Dockerfile` nor the Compose files set `TZ` or a locale. The time source is not provided: no shipped file
configures a clock or its synchronisation, which is left to the host. The procedure of [deploy.md](deploy.md) §12 sends
every line of the host to a second machine, over TLS, which the host cannot read or change there, and mails on repeated
failed sign-ins and on certificate problems. Without it, export and retention are left to the host.

## Known gaps and residual risks

The preceding sections state each limit where it applies. Table 24 gathers them, because an
accreditation file needs the residual risks in one place. The last column is an input for your
action plan, not a commitment of the supplier.

**Table 24.** Known gaps and residual risks

| Gap | Consequence | What the host can do |
|---|---|---|
| Option D is not shipped and not tested: the project's tests pin the Funnel layout and do not cover an adapted file | An internal deployment behind your proxy is your own integration | Build it from the reusable parts and test it |
| No role: every reader of option C sees every export; options A and B have no authentication | Two groups with different schedules cannot be told apart inside one stack | Run two stacks; authenticate in front of A and B |
| A copy of the session cookie of a session nobody signs out reads until 30 minutes idle or 8 hours, and a page a copy had open before a typed sign-out address lives by the same limits; a copy of Pocket ID's cookie lives 15 minutes | Who copies a cookie from a reader's device reads until then | Have readers use **Sign out**, which ends every copy; remove a reader's line to end at once; `docker compose restart sessions xerscope` ends every session and closes the pages already open |
| No record of the files and pages opened or downloaded | No trail of who read what, beyond the sign-ins | Log at a proxy of your own if you need it |
| No test of the project exercises Funnel, the tailnet policy or the real Let's Encrypt certificate (CI exercises issuance against Pebble) | The entry point of option C is proven on your tailnet only | Test the published URL after each change of the stack |
| Option C is an Internet entry point relayed by a third party | The URL is reachable from any network, and the relay is outside your control | Rate the exposure in your risk analysis; compare with an internal entry point |
| Outbound hosts and ports of the Tailscale containers are not established; no proxy variable is set | The flow matrix of option C cannot be closed from the files. An egress filter that opens Tailscale's flows only leaves the stack without a certificate | Obtain them from Tailscale's documentation and test; open Caddy's flow to Let's Encrypt too (table 12) |
| The certificate of each public name comes from Let's Encrypt; the public side speaks TLS 1.3 only, without session tickets, which shuts out a proxy that inspects traffic in TLS 1.2. From Caddy inwards, TLS uses the internal CA of [`deploy/pki.sh`](../deploy/pki.sh), valid 397 days | The public side needs Let's Encrypt to reach the name; past the expiry inside the stack, every page answers 502; a failed renewal outside breaks the site | Run `pki.sh` again before the expiry ([deploy.md](deploy.md) §7); set up the daily check (§12) |
| Between Caddy and the app, the app also answers TLS 1.2 (Streamlit has no setting for the oldest version) | That hop is not held to TLS 1.3 by the server; both ends negotiate it | Accept it: the network holds three containers and has no way out |
| One physical machine for the relay, the reverse proxies and the services (ANSSI-PA-066 p. 17, R11, R12, R13) | Whoever takes the host has everything | Run the relay on a virtual machine of its own ([deploy.md](deploy.md) §13): it narrows the gap, it does not close it. See [security.md](security.md), "One physical machine" |
| A compromised tailscaled can give Caddy a false visitor address; no limit on simultaneous connections per address | Rate limits and logged addresses can be misled; a flood of connections is not bounded per address | Rate it in your risk analysis |
| Nobody watches the logs machine; whoever is root on the host can forge the certificate check's "ok" | An alert can be silenced | Monitor the logs machine with your own tools |
| Each Caddy shares the network namespace of its Tailscale node | Those two containers are not separated at network level | Accept it, or redesign in option D |
| The Tailscale containers run as root, with no capability | A flaw in tailscaled meets root inside its container | Rely on host hardening |
| Findings without a fix are listed, not blocking | An image can be published with known unfixed findings | Scan the images yourself before use |
| No release exists; `latest` moves with `main`; the packages are private | No stable version to name in a contract or a file; a host needs read access to the packages | Pin by digest; ask the supplier for a tagged release and for that access |
| No image signature; no job of the project runs the verification commands; SBOM content not established | Integrity rests on digests and on the attestation | Run the verification commands; record the results |
| One architecture, and no job of the project builds for another; reproducibility not established; CPython patch level not pinned | A rebuild can differ from the published image | Build from source in your own pipeline if you require it |
| No CPU quota, a weight only (`cpu_shares`) | One container can use the CPU that the others leave free | Add `cpus:` in your copy of the Compose file if the kernel accepts it |
| No test of the project measures the sizing figures; capacity per session not established | The default `2g` can be too small or too large | Measure with your own exports |
| Option B is not locked; `/_stcore/metrics` answers on a direct instance | Anyone on the host's loopback reads everything | Keep it for one-person use |
| **Anonymous exports** is not enforced | A reader can download plain tables | Treat downloads as sensitive as the exports |
| An upload over 1 MB passes through a temporary file (Streamlit's upload handler, as its source reads) | In option A, the file transits the system's temporary directory | Prefer the folder to the upload |
| Streamlit requests `checkip.amazonaws.com` at container start, and on a WebSocket handshake from a foreign origin, at most once per start of the app | One outbound attempt at each start in options B and D, and on the first such handshake in option A | Block it; the app runs without it |
| Browser-side requests of Streamlit's JavaScript are not established | An external request from the page cannot be ruled out from the files | Watch the page in a browser behind your proxy |
| Tracebacks of the app can quote values | Logs can hold more than the files show | Read a sample of the logs before you export them |
| No `logging:` key, no `TZ`, no time source configured | Logs are dated by the host's clock | Configure the clock synchronisation of the host and the logs machine |
| No test of the project runs with `--userns-remap`; no minimum Docker or Compose version stated | Host hardening can break the stack | Test on your hardened host |
| No test of the project runs the Docker procedures of this guide from end to end, starts `lexicon-init` in its container or starts the stack without the `XERSCOPE_LEXICON_DIR` folder | A step can behave differently on your engine | Rehearse each procedure on a test host |
| The content of the app image (no shell, no package manager, uid 65532) is stated as the `Dockerfile` reads | Those properties rest on the base image | Inspect the image that you pull or build |
| No test of the project restores the stack | A restored stack can be a new node | Rehearse a restore |
| Containers share the kernel of the host; neither Compose file sets a seccomp, AppArmor or SELinux option, and user namespace remapping is left to the host | Isolation between a container and the host rests on the kernel and on the Docker service's defaults | Harden the host and keep its kernel patched |
| The maintenance status of the third-party components is not provided | A component can reach its end of support without notice from the supplier | Follow the support policy of each publisher |
| Supplier commitments limited to `SECURITY.md`; the licence grants nothing | No notification and no end-of-support date; the times to fix of `SECURITY.md` are not a contract | Settle them in a contract |

## References

Table 25 gives each document cited in this guide with its reference, version and date as printed,
and its address on the publisher's site as of 2026-11-26.

**Table 25.** Documents cited

| Document | Reference | Version, date | Address |
|---|---|---|---|
| "Recommandations de sécurité relatives aux déploiements de conteneur Docker" | ANSSI-FT-082 | Version 1.0, 23/09/2020 | <https://messervices.cyber.gouv.fr/documents-guides/docker_fiche_technique.pdf> |
| "Guide d'hygiène informatique – Renforcer la sécurité de son système d'information en 42 mesures" | None printed | Version 2.0 - Septembre 2017 | <https://messervices.cyber.gouv.fr/documents-guides/guide_hygiene_informatique_anssi.pdf> |
| "Recommandations relatives à l'authentification multifacteur et aux mots de passe" | ANSSI-PG-078 | Version 2.0, 08/10/2021 | <https://messervices.cyber.gouv.fr/documents-guides/anssi-guide-authentification_multifacteur_et_mots_de_passe.pdf> |
| "Recommandations de configuration d'un système GNU/Linux" | ANSSI-BP-028 | Version 2.0, 03/10/2022 | <https://messervices.cyber.gouv.fr/documents-guides/fr_np_linux_configuration-v2.0.pdf> |
| "Le guide de l'homologation de sécurité des systèmes d'information" (ANSSI, with DINUM) | None printed | Version 2.2 – Mars 2026 | <https://messervices.cyber.gouv.fr/documents-guides/guide-homologation-securite-web-04-2025.pdf> |
| "Recommandations pour les architectures des systèmes d'information sensibles ou Diffusion Restreinte" | ANSSI-PG-075 | Version 1.2, 24/09/2021 | <https://messervices.cyber.gouv.fr/documents-guides/anssi-guide-recommandations_architectures_systemes_information_sensibles_ou_diffusion_restreinte-v1.2.pdf> |
| "Recommandations pour l'hébergement dans le cloud des systèmes d'information sensibles" | None printed | Version 1.0 – Juillet 2024 | <https://messervices.cyber.gouv.fr/documents-guides/20240814_np_anssi_recommandations_hebergement_cloud_si_a5_v1g_fr.pdf> |
| "Prestataires de services d'informatique en nuage (SecNumCloud) – référentiel d'exigences" | None printed | Version 3.2 du 8 mars 2022 | <https://cyber.gouv.fr/sites/default/files/document/secnumcloud-referentiel-exigences-v3.2.pdf> |
| "Recommandations relatives à l'interconnexion d'un système d'information à Internet" | ANSSI-PA-066 | Version 3.0, 19/06/2020 | <https://messervices.cyber.gouv.fr/documents-guides/anssi-guide-passerelle_internet_securisee-v3.pdf> |
| "Recommandations sur le nomadisme numérique" | ANSSI-PA-054 | Version 2.0, 13/11/2023 | <https://messervices.cyber.gouv.fr/documents-guides/guide_nomadisme_anssi_pa_054_v2.pdf> |
| "Les Essentiels – Architecture sécurisée de SI" | None printed | V1.0 (08/25) | <https://messervices.cyber.gouv.fr/documents-guides/anssi_essentiels_architecture_securisee_v1.0.pdf> |
| "NIS 2 – Transposition nationale – Mesures de gestion des risques en matière de cybersécurité – ReCyF : Référentiel Cyber France (ReCyF)" | None printed | Version 2.5 du 17/03/2026, working document | <https://messervices.cyber.gouv.fr/documents-ressources/20260317_NIS_V2_ReCyF_v2.5.pdf> |
| ANSSI page "Directive NIS 2" | None | No date printed; page as of 2026-11-26 | <https://messervices.cyber.gouv.fr/nis2> |
| "Instruction générale interministérielle sur la protection du secret de la défense nationale" (SGDSN, IGI 1300) | None printed on the cover | File `igi-1300-20210809.pdf` | <https://www.sgdsn.gouv.fr/files/files/Nos_missions/igi-1300-20210809.pdf> |
| "La sécurité des activités d'importance vitale – Objectifs et enjeux" (SGDSN) | None | No date printed; PDF created 14/03/2016 | <https://www.sgdsn.gouv.fr/files/files/Nos_missions/plaquette-saiv.pdf> |
| "Guide de la sécurité des données personnelles" (CNIL) | None | Sheets dated 14 mars 2024 | <https://www.cnil.fr/fr/guide-de-la-securite-des-donnees-personnelles>; the sentence on article 32 is on <https://www.cnil.fr/fr/securite-avant-propos> |
| CNIL, "Donnée personnelle" and "Le registre des activités de traitement" | None | Register page dated 13 avril 2018 | <https://www.cnil.fr/fr/definition/donnee-personnelle>, <https://www.cnil.fr/fr/RGPD-le-registre-des-activites-de-traitement> |

### Documents cited through another document

This guide names the following documents only through a document of table 25 that cites them, and it
reports nothing from their own text:

- the II 901 (Instruction interministérielle n° 901/SGDSN/ANSSI du 28 janvier 2015);
- the Décret n° 2022-513 du 8 avril 2022;
- the Loi de programmation militaire and the code de la défense;
- the NIS 2 transposition law and its decrees;
- the RGS v2.0 documents;
- every text published on `legifrance.gouv.fr`.

No document of table 25 defines the content of a "dossier d'exploitation" or of a "dossier
d'installation", and none addresses container images, registries or image signatures.
