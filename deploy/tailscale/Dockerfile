# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# Tailscale for deploy/compose.yaml (the two nodes), with the Alpine fixes its image does not carry.
# A NAS cannot build, so .github/workflows/image.yml builds this one next to the app's and Caddy's:
# ghcr.io/xerscope/xerscope-tailscale, and a Docker Hub copy when that leg is configured.
#
# The tag is pinned by digest (the multi-arch index of the tag, as for Caddy: deploy/caddy/Dockerfile);
# Dependabot proposes tag and digest together (.github/dependabot.yml).
#
# Alpine fixes tailscale:v1.106.4 does not carry (scanned 2026-12-09); drop a package from the line once
# a Tailscale release ships its fix, and the line with the last one. A finding with a fix fails the
# scan, and no scan exception is kept:
#   busybox, busybox-binsh, ssl_client: CVE-2026-140044 (fixed in 1.37.0-r21)
#   libcrypto3, libssl3: CVE-2026-107494 (3.5.10-r0), CVE-2026-124709 (3.5.9-r2)

FROM tailscale/tailscale:v1.106.4@sha256:f35eb2bb8142b452a8f3bd04b163406200c3a28cb11437b539efdec9bad23a9c
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client libcrypto3 libssl3 \
  && apk info -v busybox ssl_client libssl3 | sort
