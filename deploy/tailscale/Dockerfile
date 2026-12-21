# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# Tailscale for deploy/compose.yaml (the two nodes): the release image, with its three Go programs
# compiled again and the Alpine fixes it does not carry. A NAS cannot build, so
# .github/workflows/image.yml builds this one next to the others: ghcr.io/xerscope/xerscope-tailscale,
# and a Docker Hub copy when that leg is configured.
#
# Why compile: v1.106.5 is built with Go 1.27.4 and golang.org/x/net 0.62.0. Its programs carry
# CVE-2026-97044 (x/net, fixed in 0.64.0; Go, fixed in 1.27.5), CVE-2026-97048, CVE-2026-97049,
# CVE-2026-97050 and CVE-2026-97053 (Go, fixed in 1.27.5). A finding with a fix fails the scan, and no
# scan exception is kept.
#
# The source is the module tailscale.com at the release's tag: Go checks it, and every module it
# requires, against the public checksum database (sum.golang.org). The tags and the version stamps are
# those of the release's own build (build_docker.sh, target "client").
#
# To bump: the tag and digest of FROM (Dependabot proposes them), then VERSION and COMMIT (the commit
# the release tag points to). Back to the release's own programs once it is built with the versions above.
#
# Alpine fixes the release image does not carry (scanned 2026-12-21); drop a package once it does:
#   busybox, busybox-binsh, ssl_client: CVE-2026-124747 (fixed in 1.37.0-r35), CVE-2026-38754 (1.37.0-r33)
#   libcrypto3, libssl3: CVE-2026-107494 (3.5.10-r0)

FROM golang:1.27.5-alpine3.24@sha256:73ccbb50bd7aee45389a12248d61e76f144a841429551fd6208201b535b09868 AS build
ARG VERSION=1.106.5
ARG COMMIT=9427c4b5d01e9f0374794cfa58dd3afd987f617a
ENV CGO_ENABLED=0
WORKDIR /build
RUN go mod init build && go get tailscale.com@v${VERSION} golang.org/x/net@v0.64.0
RUN mkdir /out && go build -mod=mod -trimpath -tags ts_kube,ts_package_container -o /out/ \
    -ldflags "-X tailscale.com/version.longStamp=${VERSION}-t$(echo "$COMMIT" | cut -c1-9) \
      -X tailscale.com/version.shortStamp=${VERSION} -X tailscale.com/version.gitCommitStamp=${COMMIT}" \
    tailscale.com/cmd/tailscale tailscale.com/cmd/tailscaled tailscale.com/cmd/containerboot
# the build fails unless each program records the fixed Go and x/net
RUN for program in /out/*; do \
      go version "$program" | grep -q ' go1\.27\.5$' || exit 1; \
      go version -m "$program" | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0' || exit 1; \
    done

FROM tailscale/tailscale:v1.106.5@sha256:9119cc18a8d35d208f30dab95072c4311516c05f2419bc58b6f380008d10b387
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client libcrypto3 libssl3 \
  && apk info -v busybox ssl_client libssl3 | sort
COPY --from=build /out/ /usr/local/bin/
