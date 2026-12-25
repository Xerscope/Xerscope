# Sourced by the steps of .github/workflows/tests.yml (job deploy), from deploy/: the requests a visitor sends
# through the relay of ci/compose.edge.yaml, TLS end to end, the certificate checked against Pebble's root.
# The head of the answer is printed with its body, as it arrives.
visit() {   # <public name> <port of the runner> <path> [curl options]
  local name="$1" port="$2" path="$3"; shift 3
  curl --noproxy '*' -sS -i --max-time 20 --cacert ci/pebble-root.pem --connect-to "$name:443:127.0.0.1:$port" "$@" "https://$name/$path" 2>&1 | tr -d '\r' || true
}
app_get() { local path="$1"; shift; visit "$XERSCOPE_HOST" 8443 "$path" "$@"; }
auth_get() { local path="$1"; shift; visit "$XERSCOPE_AUTH_HOST" 9443 "$path" "$@"; }
