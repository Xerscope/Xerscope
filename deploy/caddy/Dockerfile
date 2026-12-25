# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# Caddy with the rate_limit handler (github.com/mholt/caddy-ratelimit) and the config adapter of notickets/
# ("caddyfile-no-tickets": no TLS session tickets, ADR-0046), for deploy/compose.yaml.
# The stock caddy image has neither, so .github/workflows/image.yml
# builds this one next to the app's: ghcr.io/xerscope/xerscope-caddy, and a Docker Hub copy
# (<docker-hub-login>/xerscope-caddy) when that leg is configured.
#
# Versions, bumped together:
#   - the two caddy tags, each pinned by digest: one Caddy release (Dependabot proposes tag and
#     digest together, .github/dependabot.yml). The digest is the multi-arch index of the tag:
#       docker buildx imagetools inspect caddy:2.11.9          (first line, "Digest:")
#     or, without Docker, hub.docker.com/v2/repositories/library/caddy/tags/2.11.9 ("digest");
#   - the module: a pseudo-version, i.e. one commit of caddy-ratelimit, bumped by hand
#     (Dependabot does not read a RUN line). Its only tag, v0.1.0 (2024), predates the
#     rejection of unknown subdirectives (a typo was silently ignored) and ipv6_prefix.
# Go checks every module against the public checksum database (sum.golang.org): a moved
# tag or a rewritten commit fails the build instead of changing the binary.
#
# Two modules are replaced, and the build fails unless the binary records the replacing versions:
#   - golang.org/x/net by 0.64.0: Caddy 2.11.9 pins v0.60.0, which carries CVE-2026-78661 (denial of
#     service on crafted HTML, fixed in 0.62.0) and CVE-2026-97044 (fixed in 0.64.0);
#   - github.com/klauspost/compress by 1.20.2: CVE-2026-116591 (denial of service, 1.20.1 and before).
# Drop a replace once a Caddy release requires the fixed version: a replace pins one version, so a newer
# one required by Caddy would be held back.
# github.com/go-jose/go-jose/v4: Caddy 2.11.9 requires v4.1.6, which fixes CVE-2026-116587 (cubic
# CPU time on crafted RSA JWKs; 2.11.8 pinned v4.1.5). No replace; the build fails unless the binary
# records v4.1.6.
#
# Go: the builder of Caddy 2.11.9, rebuilt upstream on 2026-12-13, holds Go 1.27.5, which fixes
# CVE-2026-97044, CVE-2026-97048, CVE-2026-97049, CVE-2026-97050 and CVE-2026-97053 in the standard
# library (1.27.4 had fixed CVE-2026-97054). The build fails unless the binary records go1.27.5: a
# builder digest bumped to an older Go is caught here.
#
# User and capabilities: Caddy listens on 127.0.0.1:8080, which needs no privilege, so the image runs as
# 65532 (the uid of the stack's other images) and its binary carries no file capability. The builder
# image sets XCADDY_SETCAP=1 (xcaddy then runs setcap cap_net_bind_service=+ep); the build turns it off
# and fails if the copied binary carries any capability. deploy/compose.yaml adds none back.

FROM caddy:2.11.9-builder@sha256:409a9e515de42fb07fda78ac23b0c37f75d6a039858c399cad3de5c1c97eeeeb AS build
COPY notickets /src/notickets
RUN XCADDY_SETCAP=0 xcaddy build --with github.com/mholt/caddy-ratelimit@v0.1.1-0.20260612195517-5625512f24f6 \
    --with github.com/xerscope/xerscope/deploy/caddy/notickets=/src/notickets \
    --replace golang.org/x/net=golang.org/x/net@v0.64.0 \
    --replace github.com/klauspost/compress=github.com/klauspost/compress@v1.20.2 \
  && go version -m /usr/bin/caddy | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0' \
  && go version -m /usr/bin/caddy | grep -Eq 'github\.com/klauspost/compress[[:space:]]+v1\.20\.2' \
  && go version -m /usr/bin/caddy | grep -Eq 'github\.com/go-jose/go-jose/v4[[:space:]]+v4\.1\.6' \
  && go version /usr/bin/caddy | grep -q ' go1\.27\.5$'   # go version -m: fields are tab-separated

FROM caddy:2.11.9@sha256:ba5419d52b77fc3e52d78418342ed27f009d9d36dbae790d12a5dfbbde1b4ab7
# Alpine fixes the image does not carry yet (scanned 2026-12-22); drop a package once a rebuilt image
# ships its fix, and the line with the last one. None is reached here (Go binaries: no OpenSSL; busybox's
# httpd and wget's FTP are never run), but a finding with a fix fails the scan:
#   busybox, busybox-binsh, ssl_client: CVE-2026-38754 (fixed in 1.37.0-r33), CVE-2026-124747 (1.37.0-r35)
#   busybox, busybox-binsh, ssl_client: CVE-2026-140044 (1.37.0-r32)
#   libcrypto3, libssl3: CVE-2026-107494 (3.5.10-r0), CVE-2026-124709 (3.5.9-r2)
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client libcrypto3 libssl3 \
  && apk info -v busybox ssl_client libssl3 | sort
COPY --from=build /usr/bin/caddy /usr/bin/caddy
# the build fails here, not on the host, if the module is missing
RUN caddy list-modules | grep -qx http.handlers.rate_limit && caddy version
# the adapter turns session tickets off, and refuses a Caddyfile without TLS instead of passing it as it is
RUN printf 'https://localhost {\n\ttls internal\n}\n' | caddy adapt --adapter caddyfile-no-tickets --config - \
  | grep -q '"session_tickets":{"disabled":true}'
RUN ! printf 'http://localhost {\n}\n' | caddy adapt --adapter caddyfile-no-tickets --config -
# no file capability on the binary: getcap prints nothing (a missing getcap fails the build too)
RUN capabilities=$(getcap /usr/bin/caddy) && [ -z "$capabilities" ]
USER 65532:65532
