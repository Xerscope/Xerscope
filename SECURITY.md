# Security

Supported: the `main` branch and the latest published image.

Report a vulnerability through GitHub's private vulnerability reporting on this repository
(Security tab → Report a vulnerability), not in a public issue. Expect an acknowledgement
within a week.

In scope:

- the parser and the analyses: a crafted `.xer` or P6 XML file must not do more than fail to
  load;
- the web app's defaults: `localhost` only, XSRF on, telemetry off, uploads held in the
  session's memory and never saved by xerscope's own code (while a file over 1 MB arrives,
  Streamlit's upload handler passes it through a temporary file of the system's temporary
  directory, deleted once read), a folder typed in the Files window read only under
  `XERSCOPE_FOLDER_ROOT`, and no session opened under another host name than `localhost`, `127.0.0.1` or
  `::1`, so that a web page cannot reach the app by DNS rebinding (`STREAMLIT_SERVER_ALLOWED_HOSTS`, set by
  `xerscope app` when it listens on this computer only and by `compose.yaml`; it covers the WebSocket the pages
  run on, not Streamlit's plain HTTP routes; with any other `--host`, the list is yours to set);
- what leaves the app: every CSV neutralised against formula injection (`csv_safe.py`),
  downloads anonymised by default (*Anonymous exports*);
- the container image: non-root, read-only root filesystem; port 8501 published on
  127.0.0.1 only in `compose.yaml`, none in `deploy/`;
- the remote stack in `deploy/`: Tailscale Funnel, the visitor's TLS ended in Caddy (ADR-0046), Caddy's rate limits and secret URL prefix,
  each reader's passkey sign-in (Pocket ID, oauth2-proxy, the readers file, the app's session
  limits and "My sessions", ADR-0031), TLS with the internal CA of `pki.sh` between the
  containers (docs/security.md, Connections), the route and PKCE filter in front of Pocket ID, the app's container without a route to the internet, the data locked
  to the exports folder (`XERSCOPE_DATA_LOCKED`: no folder field, no `.xer` upload, no Debug
  page unless `XERSCOPE_DEBUG_PAGE` asks for it), and the `lexicon-init` service run without
  network.

Out of scope: the security of a deployment that changes those defaults, the Tailscale, Caddy,
oauth2-proxy and Pocket ID software themselves (the `caddy-ratelimit` module included; a flaw
there goes to its own project, and their advisories are followed: ADR-0031), and the third-party
schedules the tests download.

Dependencies are pinned in `uv.lock` with version floors in `pyproject.toml`; GitHub
Actions are pinned by commit SHA and the base images by digest; the build backend is pinned with
its hashes in `uv.lock` and the Dockerfile frontend by digest (both bumped by hand, ADR-0026).
Dependabot proposes updates (Python, Actions, Docker) after a seven-day cooldown, security updates
without delay; a bump by hand takes a younger release only when its publisher has announced it. In CI,
`pip-audit` and `bandit` run on every pull request, every push to `main` and every Monday;
CodeQL on every pull request, every push to `main` and every Monday; Trivy scans the
published images every day.

Time to fix, counted from the day a fixed version exists (or from the report, for a flaw in xerscope):

| Severity | Fixed on `main` and in the published images within |
|---|---|
| Critical | 7 days; 3 days when it is already exploited (its publisher says so, or CISA's Known Exploited Vulnerabilities catalog lists it) |
| High | 14 days |
| Medium | 30 days |
| Low | 90 days |

A scan that finds a fixable High or Critical flaw stops the publication; no exception file (ADR-0028). Other updates are merged, or
refused with a reason, within 30 days.

Who may do what, what is logged, the keys and the limits of the remote stack: [docs/security.md](docs/security.md).
