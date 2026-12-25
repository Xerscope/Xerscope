#!/bin/sh
# On the logs machine, once a day (docs/deploy.md §12): a mail when certificates.py, on the app's machine, has
# written no "ok" for 3 days: the mail leaves on the third (ADR-0046). One silence covers a check that no longer
# runs, a search that keeps failing, a certificate problem left as it is and logs that stopped arriving (ADR-0045).
#
#   sh silence.sh <admin@example.com>      # LOGS and SENDMAIL: the tests'
set -eu

to=$1
folder=${LOGS:-/var/log/xerscope}
for days in 0 1 2; do               # today's file and the two before: each is named by this machine's date
  file="$folder/$(date -d "$days days ago" +%F).log"
  # anchored: after the two times and the machine's name, the program. A visitor's words, quoted further on in
  # a line of Caddy's, do not count
  if [ -f "$file" ] && grep -qE '^[^ ]+ [^ ]+ [^ ]+ xerscope-certificates(\[[0-9]+\])?:? ok: ' "$file"; then exit 0; fi
done
printf 'To: %s\nSubject: xerscope: no news from the certificate check\n\n%s\n' "$to" \
  "No \"ok\" from xerscope-certificates for 3 days. Read /var/log/xerscope on the logs machine: are lines still arriving, and what does the check say?" \
  | "${SENDMAIL:-/usr/sbin/sendmail}" -t
