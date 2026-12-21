# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# oauth2-proxy for deploy/compose.yaml: the release image with its program compiled again.
# .github/workflows/image.yml publishes it as ghcr.io/xerscope/xerscope-oauth2-proxy.
#
# Why compile: v7.15.6, the latest release, is built with Go 1.26.10 and golang.org/x/net 0.62.0. It
# carries CVE-2026-97044 (x/net, fixed in 0.64.0; Go, fixed in 1.27.5), CVE-2026-97048, CVE-2026-97049
# and CVE-2026-97053 (Go, fixed in 1.27.5). A finding with a fix fails the scan, and no scan exception
# is kept.
#
# The source is the module github.com/oauth2-proxy/oauth2-proxy/v7 at the release's tag, checked with
# every module it requires against sum.golang.org. The flags are those of the release's Makefile.
#
# To bump: the tag and digest of FROM (Dependabot proposes them), then VERSION. Back to the release's
# own image once it is built with the versions above.

FROM golang:1.27.5-alpine3.24@sha256:73ccbb50bd7aee45389a12248d61e76f144a841429551fd6208201b535b09868 AS build
ARG VERSION=v7.15.6
ENV CGO_ENABLED=0
WORKDIR /build
RUN go mod init build && go get github.com/oauth2-proxy/oauth2-proxy/v7@${VERSION} golang.org/x/net@v0.64.0
RUN go build -mod=mod -trimpath -o /out/oauth2-proxy \
    -ldflags "-X github.com/oauth2-proxy/oauth2-proxy/v7/pkg/version.VERSION=${VERSION}" \
    github.com/oauth2-proxy/oauth2-proxy/v7
# the build fails unless the program records the fixed Go and x/net
RUN go version /out/oauth2-proxy | grep -q ' go1\.27\.5$' \
  && go version -m /out/oauth2-proxy | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0'

FROM quay.io/oauth2-proxy/oauth2-proxy:v7.15.6@sha256:c3415e8660af553f5e18f5d90db050614c02493c0ac6260ac59442f6d9b12048
COPY --from=build /out/oauth2-proxy /bin/oauth2-proxy
