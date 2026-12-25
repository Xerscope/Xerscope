# ADR-0045: The logs go to a second machine, which the app's cannot read or change

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-24 |
| Scope | `deploy/logs/` (new), `docs/deploy.md` §12, `docs/security.md`, the `deploy` job of `.github/workflows/tests.yml` |
| Sources | OWASP ASVS 5.0.0 16.2.2, 16.4.1, 16.4.2, 16.4.3; the maintainer's decision of 2026-12-24 |

## Context

The containers write their logs on the machine that runs them. Someone who takes that machine can erase what
they did, and nobody is told that sign-ins fail. ASVS 16.4.3 asks for "a logically separate system for
analysis, detection, alerting, and escalation", so that a breach of the application does not reach the logs.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Leave them on the app's machine | none | 16.4.2 and 16.4.3 stay open |
| A second virtual machine on the same computer | a kernel and its memory for one small service | lost with the computer, unless its backup covers them |
| **An unprivileged container of the hypervisor, in the internal zone (chosen)** | 512 MB of memory, one certificate script a year | the same; it shares the hypervisor's kernel, not the app's |
| Another computer | a purchase, one more system to update | none for the logs |
| An online service | a subscription | the readers' emails and addresses leave the house |

For the transport:

| Option | Limit |
|---|---|
| Docker's own `syslog` driver over TLS | keeps nothing while the receiver is off, and a container does not start without it |
| Vector on both sides, in Docker (tried) | Docker, so a virtual machine, for the receiver; an image followed by hand; no mail |
| syslog over TCP with TLS | not acknowledged: the lines in flight are lost when the connection drops |
| **RELP over TLS, by rsyslog, with a queue on disk (chosen)** | a second syslog package on both machines (`rsyslog-relp`) |

## Decision

- Docker writes to the system's journal (`journald` driver); rsyslog sends every line of the app's machine, its
  own sign-ins and `sudo` included, to the logs machine.
- Each machine proves its name with a certificate of an authority made for this link only (`certs.sh`), apart
  from the one of `pki.sh`. Its key is never written to disk.
- The logs machine names each file after its own date. The app's machine can add a line, and nothing else: it
  has no account there, and the firewall lets it reach one port.
- While the logs machine is off, lines wait on the app's disk, up to 1 GB.
- Five failed sign-ins, each within 10 minutes of the one before, send one mail. It holds no address and no email.
- The logs travel in TLS 1.3 only.
- A `problem` or `could not look` of the certificate check sends a mail, once a day at most; no `ok` of it by the third
  day sends another, which
  is also the alert that lines stopped arriving (ADR-0046, "Watching the certificates").
- A day's file goes after 90 days, as Pocket ID's audit log.

## Privacy

The logs hold the readers' emails, addresses and browsers (docs/security.md, What is logged), as before; nothing
new is collected and nothing leaves the house but the text of the alert, which names nobody.

## Verification

`tests/test_logs.py` runs both rsyslogd on the files of `deploy/logs/`, in the `deploy` job:

- the logs machine loses its power, 100 lines are written meanwhile: none is missing once it is back;
- the app's machine restarts or loses its power during that time: two lines at most are missing;
- four refusals send no mail, the fifth sends one, without the address, however long the address and the host are;
- a sender with a certificate of the same authority and another name is refused;
- a line break inside a message does not make a second line;
- TLS 1.2 is refused by the logs machine.

Measured with it on 2026-12-24: 20 000 lines of 1 kB sent at once, all received in 10 s; about 11 MB of memory for the
receiver. Not run yet: the real machines (backlog).

## Consequences

- The two lines a restart may lose stay in the journal of the app's machine.
- An intruder on the app's machine can still send false lines, stop sending, or fill the disk of the logs
  machine. Lines already sent stay. Lines that stop arriving are told on the third day (`silence.sh`); an intruder who is root
  there can forge the daily `ok`.
- rsyslog cuts a line at 8 kB (its default `maxMessageSize`), and what a visitor writes comes before the status the mail
  reads: a header of 9 kB kept a failed sign-in out of the mail (seen on 2026-12-24 with the real Caddy and Pocket ID). caddy-auth's
  access log now holds no request header, 253 characters of the host and 1000 of the address; the browser, 300
  characters, comes after the status.
- Pocket ID also takes a sign-in at `/api/webauthn/login/%66inish`, which the mail's rule does not match: caddy-auth
  answers 404 to an encoded address of the two sign-in calls.

## References

- `deploy/logs/send.conf`, `deploy/logs/receive.conf`, `deploy/logs/certs.sh`, `deploy/logs/retention.conf`.
- [ADR-0031](0031-per-reader-passkeys-pocket-id-oauth2-proxy.md): what each component logs.
