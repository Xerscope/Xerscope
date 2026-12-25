#!/bin/sh
# Internal CA for deploy/compose.yaml (ADR-0031, OWASP ASVS 5.0.0 12.3.3 and 12.3.4): every hop
# inside the stack (Caddy -> oauth2-proxy, Caddy -> app, Caddy and oauth2-proxy -> Pocket ID, oauth2-proxy -> the session store) is TLS, each
# client trusting this CA only. The certificates of the two public names are not made here: each Caddy gets
# its own from Let's Encrypt (ADR-0046). Run once from this folder, as root on the host:
#
#   sh pki.sh <app-uid>          # the app's account, XERSCOPE_UID (65532 by default)
#
# It writes pki/: ca.crt (public), one certificate and key per server. A key is readable by the
# account of the container that serves it, and by nobody else. The CA key signs the four
# certificates, then is deleted: a new certificate means a new CA, i.e. this script again
# (once a year, before the certificates expire: openssl x509 -enddate -noout -in pki/app.crt).
set -eu

app_uid="${1:-65532}"
case "$app_uid" in *[!0-9]*|"") echo "usage: sh pki.sh <app-uid>" >&2; exit 2 ;; esac
days=397                       # the longest validity browsers accept for a public certificate
out=pki
umask 077
rm -rf "$out.new" && mkdir "$out.new"
cd "$out.new"

# The CA signs itself from a request with exactly the extensions of ca.ext: `req -x509 -addext` would add
# them on top of the openssl.cnf defaults, and some builds already put basicConstraints there.
# Go (Caddy, oauth2-proxy) refuses a certificate holding an extension twice.
openssl ecparam -name prime256v1 -genkey -noout -out ca.key
openssl req -new -key ca.key -subj "/CN=xerscope internal CA" -out ca.csr
printf 'basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n' > ca.ext
openssl x509 -req -in ca.csr -signkey ca.key -sha256 -days "$days" -extfile ca.ext -out ca.crt
rm -f ca.csr ca.ext

# name: the service's network alias, the name its clients dial
issue() {
  name="$1"
  openssl ecparam -name prime256v1 -genkey -noout -out "$name.key"
  openssl req -new -key "$name.key" -subj "/CN=$name" -out "$name.csr"
  printf 'subjectAltName=DNS:%s,DNS:localhost\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n' \
    "$name" > "$name.ext"
  openssl x509 -req -in "$name.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -sha256 -days "$days" \
    -extfile "$name.ext" -out "$name.crt"
  rm -f "$name.csr" "$name.ext"
}
issue app       # Streamlit (server.sslCertFile), dialled by caddy
issue oauth2    # oauth2-proxy, dialled by caddy
issue idp       # Pocket ID, dialled by caddy-auth and oauth2-proxy
issue sessions  # the session store (Valkey), dialled by oauth2-proxy

rm -f ca.key ca.srl
chmod 755 .                            # the containers' accounts open the folder; each key stays 600
chmod 644 ca.crt app.crt oauth2.crt idp.crt sessions.crt
chmod 600 app.key oauth2.key idp.key sessions.key
chown "$app_uid" app.key               # the app runs as XERSCOPE_UID
chown 65532 oauth2.key idp.key sessions.key   # the distroless images' nonroot user; Valkey runs as it too
cd ..
rm -rf "$out" && mv "$out.new" "$out"
echo "pki/: CA and four certificates, valid $days days"
