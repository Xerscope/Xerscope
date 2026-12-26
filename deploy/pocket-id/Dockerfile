# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# Pocket ID for deploy/compose.yaml: the pinned release, its binary compiled again with a Go and a
# golang.org/x/net that carry the fixes its image lacks. The host pulls and never builds:
# .github/workflows/image.yml builds this one next to the app's: ghcr.io/xerscope/xerscope-pocket-id,
# and a Docker Hub copy when that leg is configured. No scan exception is kept (ADR-0028).
#
# v2.19.3 is the last release of the v2 line (v3 is out since 2026-12-10: another major version, its
# migration is docs/backlog.md's) and holds Go 1.27.4 and x/net v0.62.0:
#   stdlib: CVE-2026-97044, CVE-2026-97048, CVE-2026-97049, CVE-2026-97050, CVE-2026-97053 (fixed in 1.27.5)
#   golang.org/x/net: CVE-2026-97044 (fixed in 0.64.0)
#   axios 1.20.0, in the pages: CVE-2026-139876 (fixed in 1.21.0)
# Once a release carries them all, go back to its published image and delete this file.
#
# The source is the commit the release's image names (org.opencontainers.image.revision), built as its
# .goreleaser.yaml does: the pages first (they are embedded in the binary; npm packages from the
# release's lock file, where axios alone is raised, its archive checked against the sha512 written here),
# then the server. The list of the pages' packages (SBOM) the image shows is this build's. The build fails
# unless the binary and that list record the expected versions.
# The release is named in the commit, the version and the runtime image: bump them together.
#
# Three changes to its OpenID provider, internal/oidc/provider.go (ADR-0031; OWASP ASVS 5.0.0):
#   10.4.6: an authorization request without a code_challenge, or with any method but S256, is refused
#     (EnforcePKCE; EnablePKCEPlainChallengeMethod false, a missing method being "plain");
#   10.4.8: no refresh token is accepted: the two handlers of that grant are left out. One is still issued,
#     and buys nothing; no client of this stack refreshes (oauth2-proxy, --cookie-refresh=0).
# The build fails when one of the lines to change is no longer there exactly once, or another refresh
# handler appears: read the new provider.go then. The discovery document still announces "plain" and
# the refresh_token grant.
#
# One change to its login codes, internal/onetimeaccess/service.go (ADR-0048; ASVS 6.3.1): 12 characters for
# every duration. The release makes 6 for one of 15 minutes or less. The build fails in the same way.

FROM ghcr.io/voidzero-dev/vite-plus:1.12.0@sha256:3f8cc3c3c4e1ae9f506a369ac9552774e8bb51c32546f35a5dd2d41f6a49be2a AS pages
ENV CI=true
WORKDIR /app
ADD --chown=vp:vp https://github.com/pocket-id/pocket-id.git#c0abd9322d0a67e200434baacc662e9c7cde1389 .
# axios 1.20.0 -> 1.21.0 (the same dependencies): both sha512 are those of registry.npmjs.org
RUN sed -i -e 's|axios@1\.20\.0|axios@1.21.0|' -e 's|version: 1\.20\.0(debug@|version: 1.21.0(debug@|' \
    -e 's|sha512-r8aOh8j9cGKpgQAqpzrUHnSIc6a59Y3Xf/cv8sy1DrHCkZHzQGEuoq1tARk6qSyDdtQGSDgpb9kFlruzPvrgwg==|sha512-YCzXMB53Q9PZBsh7yN7wtapit4WepwcHS2fP8QhGsBxSz5YtgYobV7GGlWlAJi+RxfU77GQTQi2DSLUma42EYA==|' \
    pnpm-lock.yaml
RUN vp -C frontend install --frozen-lockfile && BUILD_OUTPUT_PATH=dist vp -C frontend run build \
  && mv frontend/dist/cyclonedx/frontend.cdx.json frontend.cdx.json && rm -r frontend/dist/cyclonedx \
  && grep -q 'pkg:npm/axios@1\.21\.0' frontend.cdx.json && ! grep -q 'pkg:npm/axios@1\.20\.0' frontend.cdx.json

FROM golang:1.27.5-alpine3.25@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS build
WORKDIR /src
ADD https://github.com/pocket-id/pocket-id.git#c0abd9322d0a67e200434baacc662e9c7cde1389 .
COPY --from=pages /app/frontend/dist backend/frontend/dist
WORKDIR /src/backend
RUN set -e; f=internal/oidc/provider.go; \
  for line in 'EnablePKCEPlainChallengeMethod:[[:space:]]+true,' 'EnforcePKCEForPublicClients:[[:space:]]+true,' \
    'compose\.OAuth2RefreshTokenGrantFactory,' 'compose\.OpenIDConnectRefreshFactory,'; do \
    test "$(grep -Ec "^[[:space:]]*$line$" $f)" -eq 1 || { echo "$f: not exactly one line $line" >&2; exit 1; }; \
  done; \
  sed -i -E \
    -e 's/(EnablePKCEPlainChallengeMethod:[[:space:]]+)true,/\1false,/' \
    -e 's/EnforcePKCEForPublicClients:[[:space:]]+true,/& EnforcePKCE: true,/' \
    -e '/compose\.(OAuth2RefreshTokenGrantFactory|OpenIDConnectRefreshFactory),/d' $f; \
  ! grep -E 'compose\.[A-Za-z0-9]*Refresh' $f || { echo "$f: a refresh handler is left" >&2; exit 1; }
RUN set -e; f=internal/onetimeaccess/service.go; line='shortTokenLength[[:space:]]+= 6'; \
  test "$(grep -Ec "^[[:space:]]*$line$" $f)" -eq 1 || { echo "$f: not exactly one line $line" >&2; exit 1; }; \
  sed -i -E 's/^([[:space:]]*shortTokenLength[[:space:]]+= )6$/\112/' $f
RUN go get golang.org/x/net@v0.64.0
RUN CGO_ENABLED=0 go build -trimpath -o /pocket-id \
    -ldflags="-w -s -buildid=2.19.3 -X github.com/pocket-id/pocket-id/backend/internal/common.Version=2.19.3" ./cmd \
  && go version -m /pocket-id | grep -Eq 'golang\.org/x/net[[:space:]]+v0\.64\.0' \
  && go version /pocket-id | grep -q ' go1\.27\.5$'

FROM ghcr.io/pocket-id/pocket-id:v2.19.3-distroless@sha256:6a0045a89b80fa6624c091786e7be132a4dde880ca64727a6b019c056b091982
COPY --from=build /pocket-id /app/pocket-id
COPY --from=pages /app/frontend.cdx.json /usr/share/doc/pocket-id/frontend.cdx.json
# the release's image has no shell: the binary itself shows that it starts, as the release's user (65532)
RUN ["/app/pocket-id", "version"]
