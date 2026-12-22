# The Trivy the CI scans images with (.github/trivy/scan.sh builds this file, once per job, as
# xerscope-trivy:pinned). The release is pinned by digest, so that Dependabot (ecosystem docker,
# .github/dependabot.yml) proposes each new one, a week after it is out.
#
# Its program is compiled again: 0.77.0, the latest release, is built with Go 1.27.4 and
# golang.org/x/net 0.62.0 and carries CVE-2026-97044 (x/net, fixed in 0.64.0; Go, fixed in 1.27.5),
# CVE-2026-97048, CVE-2026-97049, CVE-2026-97050 and CVE-2026-97053 (Go, fixed in 1.27.5). The source is
# the module github.com/aquasecurity/trivy at the release's tag, checked with every module it requires
# against sum.golang.org. A finding with a fix fails the daily scan of this image (scanner.yml), and no
# scan exception is kept.
#
# To bump: the tag and digest of FROM, then VERSION. Back to the release's own program once it is built
# with the versions above.
#
# Alpine fixes trivy:0.77.0 does not carry (scanned 2026-12-21); drop a package once it does:
#   busybox, busybox-binsh, ssl_client: CVE-2026-124747 (fixed in 1.37.0-r35), CVE-2026-38754 (1.37.0-r33)
#   libcrypto3, libssl3: CVE-2026-107494 (3.5.10-r0)

FROM golang:1.27.5-alpine3.24@sha256:73ccbb50bd7aee45389a12248d61e76f144a841429551fd6208201b535b09868 AS build
ARG VERSION=0.77.0
ENV CGO_ENABLED=0
WORKDIR /build
RUN go mod init build && go get github.com/aquasecurity/trivy@v${VERSION} golang.org/x/net@v0.64.0
RUN go build -mod=mod -trimpath -o /out/trivy \
    -ldflags "-s -w -X github.com/aquasecurity/trivy/pkg/version/app.ver=${VERSION}" \
    github.com/aquasecurity/trivy/cmd/trivy
# the build fails unless the program records the fixed Go and x/net
RUN go version /out/trivy | grep -q ' go1\.27\.5$' \
  && go version -m /out/trivy | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0'

FROM ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client libcrypto3 libssl3 \
  && apk info -v busybox libssl3 | sort
COPY --from=build /out/trivy /usr/local/bin/trivy
