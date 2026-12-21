# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# Pocket ID for deploy/compose.yaml: the release image with its program compiled again.
# .github/workflows/image.yml publishes it as ghcr.io/xerscope/xerscope-pocket-id.
#
# Why compile: v2.19.3 is built with Go 1.27.4 and golang.org/x/net 0.62.0. It carries CVE-2026-97044
# (x/net, fixed in 0.64.0; Go, fixed in 1.27.5), CVE-2026-97048, CVE-2026-97049, CVE-2026-97050 and
# CVE-2026-97053 (Go, fixed in 1.27.5). A finding with a fix fails the scan, and no scan exception is kept.
#
# The source is the commit of the release tag, fetched by its hash. The pages are built as in the
# project's docker/Dockerfile, from its own lockfile, then embedded in the program.
#
# To bump: the tag and digest of FROM (Dependabot proposes them), then VERSION and the commit in ADD.
# Back to the release's own image once it is built with the versions above.

FROM ghcr.io/voidzero-dev/vite-plus:1.4.0@sha256:5dfa2031f7d014b6376407fd99e0747bed329d792c79c184a65ec9a0765bee0e AS pages
ENV CI=true
WORKDIR /app
ADD --chown=vp:vp https://github.com/pocket-id/pocket-id.git#c0abd9322d0a67e200434baacc662e9c7cde1389 ./
RUN vp -C frontend install --frozen-lockfile && BUILD_OUTPUT_PATH=dist vp -C frontend run build

FROM golang:1.27.5-alpine3.24@sha256:73ccbb50bd7aee45389a12248d61e76f144a841429551fd6208201b535b09868 AS build
ARG VERSION=2.19.3
ENV CGO_ENABLED=0
WORKDIR /build
COPY --from=pages /app/backend ./
COPY --from=pages /app/frontend/dist ./frontend/dist
RUN go get golang.org/x/net@v0.64.0
RUN go build -trimpath -o /out/pocket-id \
    -ldflags "-X github.com/pocket-id/pocket-id/backend/internal/common.Version=${VERSION} -buildid=${VERSION}" ./cmd
# the build fails unless the program records the fixed Go and x/net
RUN go version /out/pocket-id | grep -q ' go1\.27\.5$' \
  && go version -m /out/pocket-id | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0'

FROM ghcr.io/pocket-id/pocket-id:v2.19.3-distroless@sha256:6a0045a89b80fa6624c091786e7be132a4dde880ca64727a6b019c056b091982
COPY --from=build /out/pocket-id /app/pocket-id
