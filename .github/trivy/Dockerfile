# The Trivy the CI scans images with (.github/trivy/scan.sh builds this file, once per job, as
# xerscope-trivy:pinned). The release is pinned by digest, so that Dependabot (ecosystem docker,
# .github/dependabot.yml) proposes each new one, a week after it is out.
#
# Alpine fixes trivy:0.77.0 does not carry (scanned 2026-12-09); drop the line once a Trivy release
# ships them. Trivy publishes no rebuilt image of a release, a finding with a fix fails the daily
# scan of this image (scanner.yml), and no scan exception is kept:
#   libcrypto3, libssl3: CVE-2026-107494 (fixed in 3.5.10-r0)
FROM ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
RUN apk upgrade --no-cache libcrypto3 libssl3 \
  && apk info -v libssl3 | sort
