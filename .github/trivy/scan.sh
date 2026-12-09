#!/usr/bin/env bash
# Scan an image with the Trivy built from .github/trivy/Dockerfile (xerscope-trivy:pinned, built
# here when the job does not hold it yet):
#   .github/trivy/scan.sh IMAGE [IGNOREFILE]
# Every HIGH and CRITICAL finding is listed first, those without a fix and those excepted
# included (for the record); then any finding that has a fix makes it exit 1. No scan passes an
# IGNOREFILE today (tests/test_docker.py): one would hold dated exceptions, and an entry whose
# finding is no longer in the image makes the scan exit 1 too, so an exception does not outlive
# its reason. The image is handed to Trivy as a tar (docker save): the Trivy container gets no
# access to the Docker daemon. The git of the Trivy image cannot run there (/dev/null is mounted
# over it): scanning a tar needs none.
set -euo pipefail

image=$1
ignorefile=${2:-}
trivy=xerscope-trivy:pinned   # scanner.yml scans this same image, under this name
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

docker image inspect "$trivy" > /dev/null 2>&1 || docker build -q -t "$trivy" "$(dirname "$0")" > /dev/null
docker image inspect "$image" > /dev/null 2>&1 || docker pull -q "$image"
docker tag "$image" scan-target:latest   # docker save may refuse a reference by digest
docker save scan-target:latest -o "$work/image.tar"
run() { docker run --rm -v /dev/null:/usr/bin/git:ro -v "$work:/scan:ro" -v "${TRIVY_CACHE:-$HOME/.cache/trivy}:/root/.cache/trivy" "$trivy" "$@"; }
echo "Scanning $image with $trivy: every HIGH and CRITICAL finding, fixed or not (listed, not failing)"
run image --input /scan/image.tar --severity "HIGH,CRITICAL" --exit-code 0 --no-progress | tee "$work/listed.txt"
gate=(image --input /scan/image.tar --severity "HIGH,CRITICAL" --ignore-unfixed --exit-code 1 --no-progress --skip-db-update)
if [ -n "$ignorefile" ]; then
  for id in $(sed -n 's/^  - id: //p' "$ignorefile"); do
    if ! grep -q -- "$id" "$work/listed.txt"; then
      echo "$ignorefile: $id is no longer found in $image: delete the entry"
      exit 1
    fi
  done
  cp "$ignorefile" "$work/ignore.yaml"
  gate+=(--ignorefile /scan/ignore.yaml)
fi
echo "Findings that have a fix (fail the job)"
run "${gate[@]}"
