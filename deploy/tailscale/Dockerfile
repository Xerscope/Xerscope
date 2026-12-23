# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# Tailscale for deploy/compose.yaml (the two nodes): the pinned release, its three binaries compiled
# again with a Go and a golang.org/x/net that carry the fixes its image lacks. The host pulls and never builds:
# .github/workflows/image.yml builds this one next to the app's and Caddy's:
# ghcr.io/xerscope/xerscope-tailscale, and a Docker Hub copy when that leg is configured.
# No scan exception is kept (ADR-0028).
#
# v1.106.6 is the latest release (2026-12-22) and holds Go 1.27.4 and x/net v0.62.0:
#   stdlib: CVE-2026-97044, CVE-2026-97048, CVE-2026-97049, CVE-2026-97050, CVE-2026-97053 (fixed in 1.27.5)
#   golang.org/x/net: CVE-2026-97044 (fixed in 0.64.0)
# Once a release carries both, delete the build stage and its COPY.
#
# The source is the release's Go module: its checksum and every dependency's are checked against the
# public database (sum.golang.org). Tags and version stamps are those of the release's build_docker.sh;
# the compiler is the standard Go, where Tailscale uses its own fork (github.com/tailscale/go). The build
# fails unless each binary records the expected versions.
# The release is named in the module, the stamps and the runtime image: bump them together.

FROM golang:1.27.5-alpine3.25@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS build
WORKDIR /src
RUN go mod download tailscale.com@v1.106.6 \
  && cp -r /go/pkg/mod/tailscale.com@v1.106.6/. . && chmod -R u+w . \
  && go get golang.org/x/net@v0.64.0
RUN CGO_ENABLED=0 GOBIN=/out go install -trimpath -tags=ts_kube,ts_package_container \
    -ldflags="-X tailscale.com/version.shortStamp=1.106.6 -X tailscale.com/version.longStamp=1.106.6-xerscope" \
    ./cmd/tailscale ./cmd/tailscaled ./cmd/containerboot \
  && for binary in tailscale tailscaled containerboot; do \
    go version -m "/out/$binary" | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0' \
    && go version "/out/$binary" | grep -q ' go1\.27\.5$' || exit 1; \
  done

FROM tailscale/tailscale:v1.106.6@sha256:b6f00ab1c0a8423591e587847c58ac21f64c043fc644a161a7f85791dbd94f45
# Alpine fixes the image does not carry yet (scanned 2026-12-22); drop a package once a rebuilt image
# ships its fix, and the line with the last one. None is reached here (Go binaries: no OpenSSL; busybox's
# httpd and wget's FTP are never run), but a finding with a fix fails the scan:
#   busybox, busybox-binsh, ssl_client: CVE-2026-38754 (fixed in 1.37.0-r33), CVE-2026-124747 (1.37.0-r35)
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client \
  && apk info -v busybox ssl_client | sort
COPY --from=build /out/ /usr/local/bin/
RUN tailscale version && tailscaled --version
