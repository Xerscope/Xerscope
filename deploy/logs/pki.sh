#!/bin/sh
# Make the two certificates of the log transfer (docs/deploy.md §12), on the machine that keeps the logs, as root:
#   sh pki.sh
# receiver-pki/ stays here; relay-pki/ is moved to the xerscope host (logs/relay-pki). Needs OpenSSL 3.
# The CA key is held in this script's memory only and never written: once it ends, nobody can make a third
# certificate. Run it again before 397 days, the two old folders moved away first.
set -eu

umask 077
mkdir receiver-pki relay-pki               # stops here when they exist: nothing is overwritten

ca_key=$(openssl ecparam -name prime256v1 -genkey -noout)
printf '%s\n' "$ca_key" | openssl req -x509 -new -key /dev/stdin -sha256 -days 397 -subj "/CN=xerscope logs CA" \
  -addext "basicConstraints=critical,CA:TRUE,pathlen:0" -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -out receiver-pki/ca.crt
cp receiver-pki/ca.crt relay-pki/ca.crt

issue() {   # its folder and file, what it may prove, the names it carries
  openssl ecparam -name prime256v1 -genkey -noout -out "$1.key"
  printf '%s\n' "$ca_key" | openssl req -x509 -new -key "$1.key" -CA receiver-pki/ca.crt -CAkey /dev/stdin -sha256 \
    -days 397 -subj "/CN=xerscope logs" -addext "basicConstraints=critical,CA:FALSE" \
    -addext "keyUsage=critical,digitalSignature" -addext "extendedKeyUsage=$2" -addext "subjectAltName=$3" -out "$1.crt"
  chown 65532 "$1.key"                     # the account both containers run as; mode 600
}
issue receiver-pki/receiver serverAuth DNS:log-receiver
issue relay-pki/relay clientAuth DNS:log-relay
chmod 755 receiver-pki relay-pki
chmod 644 receiver-pki/ca.crt receiver-pki/receiver.crt relay-pki/ca.crt relay-pki/relay.crt
echo "receiver-pki/ stays here, relay-pki/ goes to the xerscope host; valid 397 days"
