# ADR-0048: The relay and the services may run on two virtual machines, the firewall between them

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-25 |
| Scope | `deploy/compose.relay.yaml`, `deploy/compose.services.yaml` (new), one value of `deploy/compose.yaml`, `deploy/pocket-id/Dockerfile`, `deploy/logs/certs.sh` |
| Sources | ANSSI-PA-066 v3.0 (2020-06-19), p. 17 and 20, R5, R11, R12, R13; OWASP ASVS 5.0.0 6.3.1, 13.2.1, 13.2.4; Docker's documentation, "Packet filtering and firewalls" and "Bridge network driver"; the maintainer's decisions of 2026-12-24 and 2026-12-25 |

## Context

On one machine, tailscaled and the two Caddy, which take what the Internet sends, share a kernel with the exports, the
readers' accounts and the secrets. Whoever takes one of them and then the kernel has everything
([ADR-0046](0046-the-visitors-tls-ends-in-caddy.md)). PA-066 recommends a firewall between the servers that
relay and those that serve (R5).

One machine stays the default: this record adds a second layout, it moves nobody.

## Options considered

Where to cut:

| Option | Cost | Limit |
|---|---|---|
| One machine (as now) | none | one kernel |
| oauth2-proxy on the relay too | none | the relay would hold the cookie key and the client's secret: whoever takes it signs in as any reader |
| **tailscaled and the Caddy on the relay, all the rest on the services machine (chosen)** | two compose files | the relay faces the app, oauth2-proxy and Pocket ID themselves |
| The same, with a small Caddy in front of the services that asks the relay for a certificate (tried on 2026-12-24) | two containers, a second authority to renew each year, both Caddyfiles split | the same relay still sees what passes through it |
| Two physical machines | a purchase | answers R11 for the relay; the same files serve, later |

How the services publish a port and keep no way out. Docker publishes no port of an `internal: true` network:

| Option | Limit |
|---|---|
| Ordinary networks, the firewall alone | one rule opened for an update lets the containers out too |
| The same, with a table of nftables rules of ours on the machine | about 20 lines to keep in step with Docker's own |
| **Ordinary networks without address translation, and no DNS outside (chosen)** | a container reaches the programs of its own machine: its local firewall (`ufw`) closes them |

## Decision

- `compose.relay.yaml` holds tailscaled and Caddy, twice; `compose.services.yaml` the app, oauth2-proxy, its session
  store, Pocket ID, `issuer-keys` and `lexicon-init`. Each takes its services from `compose.yaml` (`extends`), and
  `COMPOSE_FILE` in the machine's `.env` chooses the file.
- The services machine publishes three ports, on the address given and no other: 8501 (the app), 4443 (oauth2-proxy), 1411 (Pocket ID).
  The firewall between the two machines opens them to the relay's address alone. Docker's ports bypass `ufw`.
- The rules of both Caddyfiles, `pki.sh` and `sessions.sh` do not change. `pki.sh` runs on the services machine; the relay receives `pki/ca.crt` only,
  which is public. The names `app`, `oauth2` and `idp` lead to the services machine through the relay's `extra_hosts`:
  no DNS answer can divert them, and TLS still checks them.
- oauth2-proxy and Pocket ID believe one address about a visitor, the relay's (`XERSCOPE_RELAY_ADDRESS`, `/32`). The app
  believes none: it checks the signed ID token.
- The networks of the published services have no address translation: what a container sends out keeps an address that
  nothing answers and no rule of the firewall names. Their containers ask no DNS but Docker's own (13.2.4).
- Pocket ID's login codes have 12 characters whatever their duration (`pocket-id/Dockerfile`; the release makes 6 for 15
  minutes or less). Its limit per address relies on the address the relay gives; the length of the code does not.
- Each machine sends its logs with a key of its own, both under the name the logs machine accepts (`certs.sh relay`).

## Verification

- `tests/test_two_machines.py`: every service on exactly one machine, and the same as on one machine but for its
  connections; no secret, reader, export or key on the relay; the three ports are those the Caddyfiles dial; the one
  address believed; no way out; a missing address stops the start; one machine publishes nothing.
- `docker compose config` on `compose.yaml` gives the same bytes before and after this change.
- `tests/test_docker.py` runs the change of the login codes; `tests/test_logs.py` sends a line with each machine's key.
- Run on 2026-12-25 with the images built from this repository, on two Docker daemons (Engine 29.10.2, Compose 5.8.1),
  each in a network of its own, nftables between them refusing all but the three ports: the visit of
  `scripts/signed_in.py`, 83 checks, no fault, nothing refused by the firewall. HAProxy stood in for tailscaled, Pebble for Let's Encrypt.
- On the same day, from the relay's place and without a reader's session: Pocket ID's API, the token endpoint,
  oauth2-proxy's pages and the app's pages, files and uploads all refused.
- With the firewall wide open, the app reaches no address outside, while an ordinary container beside it does; with
  address translation back on, the app does too. The workflow `signed-in` asks this of the services' side alone, on the
  runner, with an outside name, Pocket ID and the session store (`deploy/ci/no_way_out.sh`): 10 calls, six that must pass and
  four that must not. It cannot prove the firewall between two machines: turning its rule off on the real host does.

Not tried: Tailscale and Funnel in this layout, so a first certificate through the real Funnel; a real hypervisor and firewall;
the mail and the daily checks (cron, Cert Spotter with the real names) from two machines; IPv6; an older Docker or Compose.

## Consequences

What it gives: whoever takes tailscaled, a Caddy or the relay's kernel no longer has the exports folder, the accounts'
database, the readers file, the cookie key or the client's secret. They cannot make a session or sign an ID token.

What stays open:

| Risk | Its limit |
|---|---|
| A hijacked relay reads what the connected readers read: their TLS ends there | every export, since a reader reads them all, for as long as a reader's session lasts, 8 hours at most, and again at each sign-in while it is not found |
| It may take a login link as it passes, or use an administrator's open session | an account, a passkey or an API key it added survives it: after a hijack, review all three. It cannot add a line to the readers file |
| An ID token it saw stays usable against the app after a sign-out made by the address alone | 8 hours after the sign-in; the app's **Sign out** button ends it at once |
| It tells the services who visits: their limits per address, and the addresses in their logs, rest on it | a passkey and a code of 12 characters do not |
| It faces three programs directly: a flaw in one that needs no sign-in is within its reach | updates; the services have no way out |
| Another machine that takes the relay's address can call the three ports: the services know the relay by that address, not by a certificate (13.2.1 is met in part) | it needs a sign-in, as anybody |
| The two senders have one name on the logs machine: a line does not prove which of the two wrote it | the lines already received cannot be changed |
| One server, one hypervisor, one firewall | none here: whoever takes the server or the hypervisor has both machines; a firewall taken or misconfigured no longer separates them; the failure of one stops the service |

On the last line, PA-066 stays unmet. R11 lets services share a physical machine "à la condition que les services
qu'elles portent aient des besoins de sécurité et une exposition homogènes": the relay is exposed, the services are
not. The same page advises against a web server and its reverse proxy on one machine. R12 recommends equipment
dedicated to each zone. R13: "toute mutualisation des pare-feux interne et externe, même à l'aide d'instances virtuelles
distinctes déployées sur un socle physique commun, doit être proscrite"; one firewall here filters both sides. A second
physical machine for the relay would answer R11 for the relay; R13 needs a second firewall.

To run: two machines to update, one more key a year for the logs. An update of the services needs the firewall opened by
hand, for the time it takes.

## References

- [Recommandations relatives à l'interconnexion d'un système d'information à Internet](https://messervices.cyber.gouv.fr/documents-guides/anssi-guide-passerelle_internet_securisee-v3.pdf) (ANSSI-PA-066 v3.0).
- Docker: [Packet filtering and firewalls](https://docs.docker.com/engine/network/packet-filtering-firewalls/), "Docker and
  ufw"; [Bridge network driver](https://docs.docker.com/engine/network/drivers/bridge/), `enable_ip_masquerade`.
- [ADR-0031](0031-per-reader-passkeys-pocket-id-oauth2-proxy.md), [ADR-0045](0045-logs-sent-to-a-second-machine.md),
  [ADR-0046](0046-the-visitors-tls-ends-in-caddy.md).
