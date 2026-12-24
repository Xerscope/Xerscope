# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
#
# xerscope in a container: uv builds, distroless runs.
#
#   docker build -t xerscope .
#   docker compose up            # http://localhost:8501, exports read from ./exports
#
# Build stage: uv installs a managed CPython (PYTHON_VERSION, python-build-standalone, needs
# only glibc) and the locked dependencies into /app/.venv. Runtime stage: distroless "cc"
# (glibc + libstdc++ for pyarrow, no shell, no package manager), non-root user. The
# interpreter and the venv are copied at the same paths, so the venv's links still resolve.
#
# Base images are pinned by digest: a tag can be moved, a digest cannot. Dependabot
# (.github/dependabot.yml, ecosystem docker) proposes tag and digest together; the FROM
# lines are literal because it cannot follow an ARG.
# The BuildKit frontend of the first line is pinned the same way, in the five Dockerfiles
# that are published; Dependabot does not read that line, it is bumped by hand (ADR-0026).

ARG PYTHON_VERSION=3.14
# Debian security fixes the distroless base does not carry yet: package=version, space-separated.
# Each is downloaded from Debian (apt verifies the archive signature) and laid over the base,
# with its dpkg record, so the scanner reads the fixed version. Remove an entry once Dependabot
# brings a distroless digest that ships it (Trivy then reports the same version without it).
#   (empty: cc-debian13 at 14722696 ships zlib1g 1:1.3.dfsg+really1.3.1-1+deb13u1, libssl3t64
#   3.5.10-1~deb13u1 and libc6 2.41-12+deb13u6, the versions the last entries laid over it)
ARG OS_FIXES=""

FROM ghcr.io/astral-sh/uv:0.14.0-trixie-slim@sha256:0b87012c8205662b20c0bd21ac93d06455e7b1d44a2c9a07ff41c02c397ce7c8 AS os-fixes
ARG OS_FIXES
WORKDIR /pkgs
RUN mkdir -p /out/var/lib/dpkg/status.d \
  && if [ -n "${OS_FIXES}" ]; then \
       apt-get update \
       && apt-get download ${OS_FIXES} \
       && for deb in *.deb; do \
            pkg=$(dpkg-deb -f "$deb" Package) \
            && dpkg-deb -x "$deb" /out \
            && dpkg-deb -f "$deb" > "/out/var/lib/dpkg/status.d/$pkg" \
            && dpkg-deb --ctrl-tarfile "$deb" | tar -xO ./md5sums > "/out/var/lib/dpkg/status.d/$pkg.md5sums" \
            || exit 1; \
          done \
       && rm -rf /var/lib/apt/lists/*; \
     fi

FROM ghcr.io/astral-sh/uv:0.14.0-trixie-slim@sha256:0b87012c8205662b20c0bd21ac93d06455e7b1d44a2c9a07ff41c02c397ce7c8 AS build
ARG PYTHON_VERSION
ENV UV_PYTHON_INSTALL_DIR=/python \
  UV_PYTHON_PREFERENCE=only-managed \
  UV_PROJECT_ENVIRONMENT=/app/.venv \
  UV_COMPILE_BYTECODE=1 \
  UV_LINK_MODE=copy
RUN uv python install ${PYTHON_VERSION} \
  # the managed CPython ships pip, never run here (uv builds the venv, distroless has no
  # shell); its vendored msgpack, urllib3 and pkg_resources are what Trivy flags
  && rm -rf /python/cpython-*/lib/python3*/site-packages/pip \
    /python/cpython-*/lib/python3*/site-packages/pip-*.dist-info \
    /python/cpython-*/bin/pip*
WORKDIR /src
# dependencies first: this layer is reused until uv.lock changes
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
  uv sync --locked --no-dev --no-install-project --python ${PYTHON_VERSION}
COPY src ./src
# the wheel is built here: hatchling and its dependencies come from uv.lock's build constraints,
# and a build dependency without a hash stops the build
RUN --mount=type=cache,target=/root/.cache/uv \
  uv sync --locked --no-dev --no-editable --require-build-hashes --python ${PYTHON_VERSION}
# an empty mount point for the exports, owned by the runtime user (distroless has no mkdir)
RUN mkdir -p /data

FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd
COPY --from=os-fixes /out/ /
COPY --from=build /python /python
COPY --from=build /app/.venv /app/.venv
COPY --from=build --chown=nonroot:nonroot /data /data
# empty too: a new volume mounted there takes its owner, so the issuer-keys service can write (deploy/compose.yaml)
COPY --from=build --chown=nonroot:nonroot /data /issuer
ENV PATH=/app/.venv/bin:$PATH \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONUNBUFFERED=1 \
  XERSCOPE_DATA=/data \
  STREAMLIT_SERVER_FILE_WATCHER_TYPE=none
USER nonroot
WORKDIR /app
EXPOSE 8501
# Inside the container the app must listen on all interfaces to be reachable at all; what
# reaches it is decided where the port is published (compose.yaml binds 127.0.0.1 only).
# Runtime on the same Debian release as the build stage (trixie = Debian 13).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["/app/.venv/bin/python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]
ENTRYPOINT ["/app/.venv/bin/xerscope"]
CMD ["app", "--host", "0.0.0.0", "--port", "8501"]
