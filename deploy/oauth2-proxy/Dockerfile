# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# oauth2-proxy for deploy/compose.yaml: the pinned release, its binary compiled again with a Go and a
# golang.org/x/net that carry the fixes its image lacks. The host pulls and never builds:
# .github/workflows/image.yml builds this one next to the app's: ghcr.io/xerscope/xerscope-oauth2-proxy,
# and a Docker Hub copy when that leg is configured. No scan exception is kept (ADR-0028).
#
# v7.15.6 is the latest release (2026-12-22) and holds Go 1.26.10 and x/net v0.62.0:
#   stdlib: CVE-2026-97044, CVE-2026-97048, CVE-2026-97049, CVE-2026-97053 (fixed in 1.26.12 and 1.27.5)
#   golang.org/x/net: CVE-2026-97044 (fixed in 0.64.0)
# Once a release carries both, go back to its published image and delete this file.
#
# The source is the release's Go module: its checksum and every dependency's are checked against the
# public database (sum.golang.org). The build fails unless the binary records the expected versions.
# The release is named twice, in the module and in the runtime image: bump them together.

FROM golang:1.27.5-alpine3.25@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS build
WORKDIR /src
RUN go mod download github.com/oauth2-proxy/oauth2-proxy/v7@v7.15.6 \
  && cp -r /go/pkg/mod/github.com/oauth2-proxy/oauth2-proxy/v7@v7.15.6/. . && chmod -R u+w . \
  && go get golang.org/x/net@v0.64.0
RUN CGO_ENABLED=0 go build -trimpath -o /oauth2-proxy \
    -ldflags="-X github.com/oauth2-proxy/oauth2-proxy/v7/pkg/version.VERSION=v7.15.6" . \
  && go version -m /oauth2-proxy | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0' \
  && go version /oauth2-proxy | grep -q ' go1\.27\.5$'
# the error page's one inline script, whose hash deploy/Caddyfile lets the browser run: a release that changes it
# stops the build here, instead of leaving a page whose message no longer unfolds
RUN test "$(awk 'BEGIN{RS="</?script[^>]*>"} NR==2{printf "%s", $0}' pkg/app/pagewriter/error.html | sha256sum | cut -c1-64)" \
  = 89261e831cc3c874d49e8cb642ebdc1801f44dbfc2c81f59636d82a92bf2840b

FROM quay.io/oauth2-proxy/oauth2-proxy:v7.15.6@sha256:c3415e8660af553f5e18f5d90db050614c02493c0ac6260ac59442f6d9b12048
COPY --from=build /oauth2-proxy /bin/oauth2-proxy
# the release's image has no shell: the binary itself shows that it starts, as the release's user (65532)
RUN ["/bin/oauth2-proxy", "--version"]
