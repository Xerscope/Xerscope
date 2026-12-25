#!/bin/sh
# The password of the session store (deploy/compose.yaml, service "sessions"; ADR-0031). Run once from this
# folder, as root on the host, after "mkdir -p secrets":
#
#   sh sessions.sh
#
# It draws 32 random bytes and writes them in the two forms the services read:
#   secrets/sessions_client  the password, as a line of oauth2-proxy's configuration file
#   secrets/sessions_acl     Valkey's accounts: the default one off; "oauth2" with the SHA-256 of the password, the
#                            commands oauth2-proxy sends for a session and its keys only (ASVS 5.0.0 13.2.2)
# SHA-256 is the only hash Valkey's accounts take; a slow one protects a password a person chose, not 256 random bits.
# Both are owned by 65532 (the two containers' user), mode 600. To change the password, run it again and
# recreate the stack: the sessions are in memory, everybody signs in again.
set -eu

umask 077
password=$(openssl rand -hex 32)
digest=$(printf %s "$password" | sha256sum | cut -c1-64)
printf 'redis_password = "%s"\n' "$password" > secrets/sessions_client
printf 'user default off\nuser oauth2 on #%s ~__Host-xerscope-* +get +set +del +ping\n' "$digest" > secrets/sessions_acl
chown 65532 secrets/sessions_client secrets/sessions_acl
chmod 600 secrets/sessions_client secrets/sessions_acl
echo "secrets/sessions_client and secrets/sessions_acl written"
