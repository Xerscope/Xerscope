#!/bin/sh
# In CI (.github/workflows/signed-in.yml), from deploy/, the services of two machines up alone on the runner
# (COMPOSE_FILE=compose.services.yaml, ADR-0048): the containers have no way out, and the machine opens three ports.
# A silence proves nothing: each refusal has beside it a call of the same kind that passes.
#
#   sh ci/no_way_out.sh <an address outside> <its port>
#
# It does not prove the firewall between two real machines: docs/deploy.md says how to ask it.
set -u

outside=$1 outside_port=$2
name=ghcr.io
python=/app/.venv/bin/python
dial='import socket, sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 5)'
ask='import socket, sys; socket.getaddrinfo(sys.argv[1], 443)'
faults=0

expect() {                     # passes or refused, what is tried, then the command
  wanted=$1 tried=$2; shift 2
  if "$@" > /dev/null 2>&1; then got=passes; else got=refused; fi
  if [ "$got" = "$wanted" ]; then echo "ok    $tried: $got"; else echo "FAULT $tried: $got, $wanted expected"; faults=1; fi
}
ordinary() { docker run --rm --entrypoint $python "$XERSCOPE_IMAGE" -c "$@"; }
app() { docker compose exec -T xerscope $python -c "$@"; }

expect passes "an ordinary container calls outside" ordinary "$dial" "$outside" "$outside_port"
expect refused "the app calls outside" app "$dial" "$outside" "$outside_port"
expect passes "an ordinary container asks for an outside name" ordinary "$ask" $name
expect refused "the app asks for an outside name" app "$ask" $name
expect passes "the app calls oauth2-proxy" app "$dial" oauth2 4443
expect refused "the app calls Pocket ID" app "$dial" idp 1411
for port in 8501 4443 1411; do
  expect passes "the machine's port $port" python3 -c "$dial" "$XERSCOPE_SERVICES_ADDRESS" $port
done
expect refused "the machine's port 6379, the session store's" python3 -c "$dial" "$XERSCOPE_SERVICES_ADDRESS" 6379
exit $faults
