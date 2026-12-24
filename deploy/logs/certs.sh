#!/bin/sh
# Certificates of the log transport (ADR-0045): the app's machine and the logs machine each prove their
# name to the other, and trust the authority made here only. Run once a year, away from both machines
# or on the logs one, never on the app's:
#
#   sh certs.sh          # writes log-pki/app/ and log-pki/logs/: ca.crt, tls.crt, tls.key
#
# Each folder goes to its machine (docs/deploy.md §12). The authority's key is deleted at the end.
set -eu

days=397                       # as pki.sh
umask 077
rm -rf log-pki.new && mkdir -p log-pki.new/app log-pki.new/logs
cd log-pki.new

openssl ecparam -name prime256v1 -genkey -noout -out ca.key
openssl req -new -key ca.key -subj "/CN=xerscope logs CA" -out ca.csr
printf 'basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n' > ca.ext
openssl x509 -req -in ca.csr -signkey ca.key -sha256 -days "$days" -extfile ca.ext -out ca.crt

issue() {                      # folder, name on the certificate, what it is for
  openssl ecparam -name prime256v1 -genkey -noout -out "$1/tls.key"
  openssl req -new -key "$1/tls.key" -subj "/CN=$2" -out "$1.csr"
  printf 'subjectAltName=DNS:%s\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=%s\n' \
    "$2" "$3" > "$1.ext"
  openssl x509 -req -in "$1.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -sha256 -days "$days" \
    -extfile "$1.ext" -out "$1/tls.crt"
  cp ca.crt "$1/ca.crt"
}
issue app xerscope-app clientAuth
issue logs xerscope-logs serverAuth

rm -f ca.* ./*.csr ./*.ext
cd ..
rm -rf log-pki && mv log-pki.new log-pki
echo "log-pki/: one folder per machine, valid $days days"
