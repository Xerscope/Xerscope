"""The container keeps the app's security defaults (no Docker needed to run this)."""

import ast
import base64
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import missing

ROOT = Path(__file__).resolve().parents[1]


def test_compose_publishes_on_loopback_only():
    compose = (ROOT / "compose.yaml").read_text()
    ports = [line.strip() for line in compose.splitlines() if line.strip().startswith('- "') and ":8501" in line]
    assert ports == ['- "127.0.0.1:8501:8501"']
    assert ":/data:ro" in compose and "read_only: true" in compose and "cap_drop: [ALL]" in compose


@pytest.mark.oracle("standard")
def test_the_local_container_answers_under_the_names_of_its_host_only():
    """OWASP ASVS 5.0.0 4.4.2: a list of origins, against DNS rebinding. The image listens on 0.0.0.0, so
    `xerscope app` sets no list there: the compose file does. The file is read, the container is not run."""
    app = _service((ROOT / "compose.yaml").read_text(encoding="utf-8"), "xerscope")
    hosts = re.search(r'^      STREAMLIT_SERVER_ALLOWED_HOSTS: "([^"]+)"', app, re.M)
    assert hosts and hosts.group(1).split() == ["localhost", "127.0.0.1", "::1"]


@pytest.mark.oracle("standard")
def test_the_local_container_states_that_its_data_is_not_locked():
    """ADP-15: `xerscope app --host 0.0.0.0` starts locked unless told otherwise. The image listens so, behind the
    port the compose file publishes on the loopback: the file says false, and the folder field and uploads stay."""
    app = _service((ROOT / "compose.yaml").read_text(encoding="utf-8"), "xerscope")
    assert re.search(r'^      XERSCOPE_DATA_LOCKED: "false"', app, re.M) and '- "127.0.0.1:8501:8501"' in app


def test_image_runs_as_nonroot_from_the_lockfile():
    df = (ROOT / "Dockerfile").read_text()
    assert "distroless/cc-debian13:nonroot" in df and "USER nonroot" in df
    assert df.count("uv sync --locked --no-dev") == 2


def test_build_context_holds_only_the_package():
    ignore = [x for x in (ROOT / ".dockerignore").read_text().splitlines() if x and not x.startswith("#")]
    assert ignore[0] == "*" and "!src/" in ignore and "!tests/" not in ignore


def test_funnel_stack_publishes_nothing_on_the_host():
    """Tailscale userspace + Caddy auth + xerscope on an internal network: no host port, no TUN."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert not re.search(r"^\s+ports:", compose, re.M) and "network_mode: host" not in compose
    assert 'TS_USERSPACE: "true"' in compose and "internal: true" in compose
    # tailscaled needs a route out; the app has none
    for node, network in (("tailscale", "internal"), ("tailscale-auth", "identity")):
        assert re.search(rf"networks:[^\n]*\n\s+egress: \{{\}}\n\s+{network}:", _service(compose, node)), node
    for name in ("xerscope", "oauth2-proxy", "pocket-id"):
        assert "egress" not in _service(compose, name), name
    assert re.search(r"network_mode: service:tailscale\s+#", compose)  # Caddy shares the Tailscale namespace
    assert "network_mode: service:tailscale-auth" in compose  # caddy-auth the identity node's
    assert "--advertise-routes" not in compose and "exit-node" not in compose
    assert "STREAMLIT_SERVER_BASE_URL_PATH" not in compose  # Funnel strips the secret prefix: the app stays at "/"
    assert 'TS_AUTH_ONCE: "true"' in compose  # a single-use key must not be replayed on restart
    # the node state is a named volume: root without DAC_OVERRIDE cannot write a host folder owned by a host user
    assert "- tailscale-state:/var/lib/tailscale" in compose and "./tailscale-state" not in compose
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    assert "basic_auth" not in caddy and "reverse_proxy https://app:8501" in caddy
    # userspace tailscaled relays tailnet traffic to loopback: Caddy's admin API (which can
    # rewrite the config, basic_auth included) must not exist
    assert "admin off" in caddy
    env = (ROOT / "deploy" / ".env.example").read_text()
    assert "PASSWORD" not in env and "XERSCOPE_USER" not in env  # no shared login any more (ADR-0031)
    serve = (ROOT / "deploy" / "tailscale-serve.json").read_text()
    assert '"AllowFunnel"' in serve and "${XERSCOPE" not in serve  # the secret prefix is Caddy's job, not serve.json's
    assert "handle /{$XERSCOPE_PATH}/* {" in caddy and "respond 404" in caddy  # 404 before auth elsewhere
    # Caddy runs handle before route (httpcaddyfile/directives.go, 2.11.9): a route at the site's top level
    # next to the catch-all `handle { respond 404 }` never runs, and every request answers 404
    assert not re.search(r"^    route\b", caddy, re.M)
    prefix_block = caddy[caddy.index("handle /{$XERSCOPE_PATH}/* {") :]
    assert prefix_block.split("\n", 2)[1].strip().startswith("route {")  # the order written is the order run
    assert "uri strip_prefix /{$XERSCOPE_PATH}" in caddy  # Streamlit keeps serving "/"
    # no prefix in the log, the rest of the path kept: the access log's URI and redirect, the error log's URI
    assert caddy.count("regexp {$XERSCOPE_PATH} <prefix>") == 6  # the error log filters X-Forwarded-Uri too


def test_funnel_stack_pulls_the_published_image_and_takes_its_secrets_from_the_environment():
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert "build:" not in compose  # the host never builds: the image is pulled
    assert "image: ${XERSCOPE_IMAGE:-ghcr.io/xerscope/xerscope:" in compose
    for var in ("TS_AUTHKEY", "TS_AUTHKEY_AUTH", "XERSCOPE_PATH", "XERSCOPE_EXPORTS", "XERSCOPE_OIDC_CLIENT_ID"):
        assert "${" + var in compose, var  # no secret written in the file
    assert not re.search(r"tskey-auth-[A-Za-z0-9]|\$2a\$", compose)
    # the three random values are files (Compose secrets), never variables a `docker inspect` would print
    for secret in ("oidc_client_secret", "cookie_secret", "idp_encryption_key"):
        assert f"file: ./secrets/{secret}" in compose and f"/run/secrets/{secret}" in compose, secret
    wf = (ROOT / ".github" / "workflows" / "image.yml").read_text()
    assert "packages: write" in wf and "ghcr.io" in wf and "push: true" in wf


def test_only_a_tested_commit_is_published():
    """image.yml is only called by the last job of tests.yml, on a push (main or a v* tag), once every
    other job of that run passed; it builds the pushed commit and never checks out a ref taken from
    another run (no workflow_run: Scorecard Dangerous-Workflow, a fork's code near the publish token)."""
    image = (ROOT / ".github" / "workflows" / "image.yml").read_text()
    on = image[image.index("\non:") : image.index("\npermissions:")]
    assert "workflow_call:" in on
    assert not re.search(r"^  (push|pull_request\w*|workflow_run|workflow_dispatch|schedule):", on, re.M)
    assert "workflow_run" not in image and "ref:" not in image  # the checkout takes the pushed commit
    assert "if: github.repository == 'Xerscope/xerscope' && github.event_name == 'push'" in image
    tests = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert re.search(r"^name: tests$", tests, re.M)
    assert 'branches: [main]\n    tags: ["v*"]' in tests  # main and release tags only
    publish = tests[tests.index("\n  publish:") :]
    jobs = set(re.findall(r"^  ([\w-]+):$", tests[tests.index("\njobs:") :], re.M))
    needs = set(re.search(r"needs: \[([^\]]*)\]", publish).group(1).split(", "))
    # every job gates the publish; changes and moved-code run on a pull request only
    assert needs == jobs - {"changes", "moved-code", "publish"}
    # changes is skipped on a push and container needs it: with the default success() the publish was
    # skipped on every push. The condition asks each job for 'success' by name, on a push, nothing else.
    condition = publish[publish.index("    if: >-") : publish.index("    permissions:")]
    terms = [t.strip() for t in " ".join(condition.split()).removeprefix("if: >- ${{").removesuffix("}}").split("&&")]
    assert sorted(terms) == sorted(
        ["!cancelled()", "github.event_name == 'push'", *(f"needs.{job}.result == 'success'" for job in needs)]
    ), terms
    assert "uses: ./.github/workflows/image.yml" in publish and "secrets: inherit" not in publish
    callers = [p.name for p in (ROOT / ".github" / "workflows").glob("*.yml") if "workflows/image.yml" in p.read_text()]
    assert callers == ["tests.yml"] and tests.count("uses: ./.github/workflows/image.yml") == 1  # no other path
    # the image's revision label is the pushed commit: metadata-action's labels reach the build
    assert "labels: ${{ steps.meta.outputs.labels }}" in image and "org.opencontainers.image.revision" not in image


@pytest.mark.oracle("property")
def test_the_container_job_runs_the_pages_inside_the_image():
    """The health address answers without running a page: the job that gates the publish runs them with the
    image's own Python, on the volume the sample was written to, and a failure fails the job."""
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    container = workflow[workflow.index("\n  container:") : workflow.index("\n  deploy:")]
    step = container[container.index("Every page of the app runs") :]
    step = step[: step.index("\n      - ")]
    command = (
        "docker run --rm -i --network none -v exports:/data:ro -e XERSCOPE_DATA=/data/sample "
        "--entrypoint /app/.venv/bin/python xerscope:ci - < scripts/image_pages.py"
    )
    assert command in " ".join(step.replace("\\\n", " ").split())
    assert "continue-on-error" not in container and "if:" not in step


def test_a_pull_request_changing_the_image_builds_and_scans_it():
    """The container job runs on a pull request whose diff touches what the image is built or
    scanned from; the filter is grep -E on `git diff --name-only`, applied here to sample paths
    (the pattern uses only ^, $, |, groups and \\., which read the same in Python's re)."""
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    changes = wf[wf.index("\n  changes:") : wf.index("\n  container:")]
    assert "if: github.event_name == 'pull_request'" in changes and "fetch-depth: 2" in changes
    assert "git diff --name-only HEAD^1 HEAD" in changes
    pattern = re.search(r"grep -qE '([^']+)' changed\.txt", changes).group(1)
    built = ["Dockerfile", "uv.lock", "pyproject.toml", "src/xerscope/cli.py", ".github/trivy/Dockerfile"]
    built += ["scripts/image_pages.py"]
    other = ["README.md", "docs/deploy.md", "tests/test_docker.py", "deploy/caddy/Dockerfile", "src.txt"]
    assert [path for path in built + other if re.search(pattern, path)] == built
    container = wf[wf.index("\n  container:") : wf.index("\n  deploy:")]
    assert "needs: changes" in container
    cond = "if: ${{ !cancelled() && (github.event_name != 'pull_request' || needs.changes.outputs.image == 'true') }}"
    assert cond in container


@pytest.mark.oracle("property")
def test_a_pull_request_labelled_move_only_is_checked_against_its_base():
    """The moved-code job runs on a pull request carrying the label `move-only` and on nothing else,
    compares the merge commit with its base parent and fails with the script: no step may pass on
    an error, and no expression of the event is written into a shell line."""
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    job = wf[wf.index("\n  moved-code:") : wf.index("\n  audit:")]
    condition = "github.event_name == 'pull_request' && contains(github.event.pull_request.labels.*.name, 'move-only')"
    assert f"\n    if: {condition}\n" in job
    assert "fetch-depth: 2" in job and "persist-credentials: false" in job  # HEAD^1 exists, no token kept
    runs = re.findall(r"^\s+(?:- )?run: (.*)$", job, re.M)
    assert [run.split("#")[0].strip() for run in runs] == ["|"]  # the script's text, in the next test
    assert "continue-on-error" not in job and "|| true" not in job
    assert not any("${{" in run for run in runs)


def test_runs_on_main_are_never_cancelled_by_the_next_push():
    """Only a pull request's previous run is cancelled by a new push: every commit merged to main is
    tested to the end, and a publish under way is not cut."""
    workflows = (ROOT / ".github" / "workflows").glob("*.yml")
    cancels = {p.name: re.findall(r"cancel-in-progress: (\$\{\{[^}]*\}\}|\S+)", p.read_text()) for p in workflows}
    assert cancels["tests.yml"] == ["${{ github.event_name == 'pull_request' }}"]
    assert not any(c for name, c in cancels.items() if name != "tests.yml"), cancels  # publish runs in tests'


@pytest.mark.oracle("standard")
def test_a_push_to_main_is_never_cancelled_while_it_waits():
    """GitHub keeps one pending run per concurrency group and cancels it when a newer one arrives, whatever
    cancel-in-progress says (GitHub Docs, Control workflow concurrency): only a pull request shares its group
    with other runs. The publishes, which no longer follow one another by themselves, wait in one queue."""
    tests = _workflow("tests.yml")
    own = "${{ github.event_name == 'pull_request' && github.ref || github.run_id }}"
    group = "group: tests-${{ github.workflow }}-" + own
    assert f"\nconcurrency:\n  {group}\n" in tests
    publish = tests[tests.index("\n  publish:") :]
    assert "\n    concurrency:\n      group: publish\n      queue: max\n" in publish


@pytest.mark.oracle("property")
def test_a_stuck_test_is_named_and_the_test_job_ends():
    """pytest ends the process of a test still running after ten minutes and its report names the test; a process
    put in its place would run the same test again. The limit of the job is for what sticks outside a test."""
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    job = workflow[workflow.index("\n  test:\n") : workflow.index("\n  fitness:\n")]
    a_test = int(re.search(r"-o faulthandler_timeout=(\d+) -o faulthandler_exit_on_timeout=true\n", job).group(1))
    whole_job = int(re.search(r"^    timeout-minutes: (\d+)", job, re.M).group(1))
    assert "--max-worker-restart=0" in job
    assert 22 + a_test / 60 < whole_job < 360  # the longest run took 22 minutes; GitHub's own limit is 360


@pytest.mark.oracle("property")
def test_attribution_reads_the_branch_name_from_the_environment():
    """A merge commit writes the branch name into its subject on main: the attribution workflow
    checks it. The name is chosen by the pull request's author, so it reaches the shell as an
    environment variable; no `run:` block of the workflow expands an expression."""
    wf = (ROOT / ".github" / "workflows" / "attribution.yml").read_text()
    variables = re.findall(r"^ +(\w+): \$\{\{ github\.head_ref \}\}$", wf, re.M)
    assert len(variables) == 1, variables
    runs = re.findall(r"^( +)run:(.*(?:\n\1 +.*)*)", wf, re.M)
    assert len(runs) == wf.count("run:") and not any("${{" in body for _, body in runs), runs
    assert sum(f'"${variables[0]}"' in body for _, body in runs) == 1, runs


def test_ci_tools_are_pinned_to_one_release():
    """A new ruff rule or a compromised release does not reach CI unannounced: every uvx tool is
    pinned to a release, and setup-uv installs the uv release the Dockerfile builds with."""
    workflows = "".join(p.read_text() for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    tools = re.findall(r"run: uvx (\S+)", workflows)
    assert tools and all(re.fullmatch(r"[\w-]+@\d+\.\d+\.\d+", t) for t in tools), tools
    uv = re.search(r"^FROM ghcr\.io/astral-sh/uv:(\d+\.\d+\.\d+)-", (ROOT / "Dockerfile").read_text(), re.M).group(1)
    setups = re.findall(r"uses: astral-sh/setup-uv@\S+ # v\S+\n\s+with:\n((?:\s{10}\S.*\n)+)", workflows)
    assert len(setups) == workflows.count("astral-sh/setup-uv@"), setups
    assert all(f'version: "{uv}"' in block for block in setups), setups


def test_every_dependabot_version_update_waits_a_week():
    """Each ecosystem's version updates wait 7 days after a release; security updates do not wait
    (GitHub docs: cooldown applies to version updates, not security updates)."""
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text()
    entries = dependabot.split("  - package-ecosystem:")[1:]
    assert len(entries) == 9
    for entry in entries:
        days = re.search(r"^    cooldown:\n      default-days: (\d+)", entry, re.M)
        assert days and int(days.group(1)) >= 7, entry


def test_published_images_carry_provenance_and_sbom():
    """Each pushed image carries a full SLSA provenance and an SBOM, on ghcr.io and Docker Hub alike
    (one build-push step pushes every tag of both registries)."""
    image = (ROOT / ".github" / "workflows" / "image.yml").read_text()
    assert image.count("docker/build-push-action@") == 1
    step = image[image.index("docker/build-push-action@") :]
    assert "provenance: mode=max" in step and "sbom: true" in step
    assert "push: true" in step and "tags: ${{ steps.meta.outputs.tags }}" in step


def test_ci_cannot_pass_by_skipping_its_evidence():
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert "XERSCOPE_REQUIRE: reference,p6-corpus\n" in wf and "XERSCOPE_REQUIRE: reference,p6-corpus,mpxj" in wf
    assert re.search(r"uvx ruff@\S+ check src tests", wf) and re.search(r"uvx ruff@\S+ format --check src tests", wf)
    assert "pull_request:" in wf and "load: true" in wf and "_stcore/health" in wf
    assert ".github/trivy/scan.sh xerscope:ci" in wf  # the app image is scanned
    for line in wf.splitlines():
        if "uses:" in line:
            local = line.strip() == "uses: ./.github/workflows/image.yml"  # this repository's own file
            assert local or re.search(r"@[0-9a-f]{40} # v", line), line  # pinned by commit, tag in the comment


@pytest.mark.oracle("property")
def test_ci_runs_the_fuzz_tests_with_the_ci_profile():
    """The records that cite 1000 examples per property (docs/adr 0002 and 0020) hold only if a job
    selects the profile: the `test` job names it, and tests/conftest.py registers that name."""
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    test_job = re.search(r"^  test:\n(?:(?:    .*)?\n)+", wf, re.M).group()
    job_env = re.search(r"^    env:\n((?:      .*\n)+)", test_job, re.M).group(1)
    assert "      HYPOTHESIS_PROFILE: ci\n" in job_env
    assert "run: uv run pytest" in test_job  # the job that sets the profile is the one that runs the suite
    conftest = (ROOT / "tests" / "conftest.py").read_text()
    assert 'settings.register_profile("ci", max_examples=1000,' in conftest
    assert 'settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))' in conftest


def test_sidecars_hardened():
    c = (ROOT / "deploy" / "compose.yaml").read_text()
    assert c.count("cap_drop: [ALL]") == 10 and c.count("no-new-privileges") == 10
    assert "cap_add" not in c  # no capability back for anyone: the Caddys listen on 8080 as an ordinary user
    for name in ("caddy", "caddy-auth"):
        caddy = _service(c, name)
        assert 'user: "65532:65532"' in caddy, name  # the Caddy image's user, stated here too
        for folder in ("/tmp", "/config"):  # its writable folders belong to it (a bare tmpfs can be root-only)
            assert f"- {folder}:uid=65532,gid=65532,mode=700,size=16m" in caddy, (name, folder)
    app = (ROOT / "compose.yaml").read_text()  # the app's writable dirs belong to its user, not root
    assert "/home/nonroot:uid=65532,gid=65532" in app and "/tmp:uid=65532,gid=65532" in app
    remote = (ROOT / "deploy" / "compose.yaml").read_text()  # same user as `user:`, the image's nonroot by default
    uid, gid = "${XERSCOPE_UID:-65532}", "${XERSCOPE_GID:-65532}"
    assert f'user: "{uid}:{gid}"' in remote and "HOME: /home/nonroot" in remote
    assert f"/home/nonroot:uid={uid},gid={gid}" in remote and f"/tmp:uid={uid},gid={gid}" in remote
    app_and_init = _service(remote, "xerscope") + _service(remote, "lexicon-init")
    assert "65532," not in app_and_init.replace(uid, "").replace(gid, "")  # no uid written outside the variables
    assert 'TS_NO_LOGS_NO_SUPPORT: "true"' in c and 'TS_USERSPACE: "true"' in c


def test_runtime_image_carries_no_pip():
    """pip in the managed CPython is never run and its vendored packages carry CVEs."""
    df = (ROOT / "Dockerfile").read_text()
    assert "site-packages/pip " in df and "site-packages/pip-*.dist-info" in df and "bin/pip*" in df


def test_os_fixes_are_pinned_justified_and_listed_by_ci():
    """Each Debian fix laid over the distroless base names its exact version, has a comment line
    with the CVE it closes, reaches the runtime stage, and the CI job prints it on every run."""
    df = (ROOT / "Dockerfile").read_text()
    fixes = re.search(r'^ARG OS_FIXES="([^"]*)"', df, re.M)
    assert fixes, "OS_FIXES must stay a literal ARG: CI and this test read it"
    for entry in fixes.group(1).split():
        pkg, sep, version = entry.partition("=")
        assert sep and version, f"{entry}: package=version, an exact Debian version"
        assert re.search(rf"^#\s+{re.escape(pkg)}: CVE-\d{{4}}-\d+", df, re.M), f"{pkg}: no CVE comment"
    runtime = df[df.rindex("FROM gcr.io/distroless/") :]
    assert "COPY --from=os-fixes /out/ /" in runtime
    tests_yml = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert "Debian fixes laid over the distroless base" in tests_yml
    assert "GITHUB_STEP_SUMMARY" in tests_yml[tests_yml.index("Debian fixes laid over") :]


@pytest.mark.oracle("property")
def test_os_fixes_stage_builds_with_an_empty_list():
    """Once a distroless digest ships every fix, OS_FIXES is empty and the stage must still build.
    With no package, `apt-get download` exits 100 and `*.deb` matches nothing (docker build of
    the os-fixes stage with OS_FIXES="" on 43d5c06), so the download and the loop run only when
    the list holds a package, and the runtime stage still copies an existing /out."""
    df = (ROOT / "Dockerfile").read_text()
    stage = df[df.index("AS os-fixes") : df.index("AS build")]
    assert "mkdir -p /out/var/lib/dpkg/status.d" in stage
    assert stage.index("mkdir -p /out/var/lib/dpkg/status.d") < stage.index('if [ -n "${OS_FIXES}" ]')
    assert stage.index('if [ -n "${OS_FIXES}" ]') < stage.index("apt-get download ${OS_FIXES}")


def test_caddy_upstream_is_not_shadowed_by_the_tailscale_hostname():
    """Caddy shares tailscale's namespace and its /etc/hosts, where tailscale's hostname maps to
    tailscale itself: an upstream with that name reaches tailscale, not the app (502, refused)."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    hostnames = re.findall(r"^\s+hostname:\s*(\S+)", compose, re.M)
    upstreams = re.findall(r"(?:reverse_proxy|forward_auth)(?:\s+@\w+)?\s+https://([\w.-]+):\d+", caddy)
    upstreams += re.findall(r"reverse_proxy\s+https://([\w.-]+):\d+", (ROOT / "deploy" / "Caddyfile.auth").read_text())
    assert hostnames == ["xerscope", "xerscope-auth"] and sorted(set(upstreams)) == ["app", "idp", "oauth2"]
    assert not set(hostnames) & set(upstreams)
    for service, network, alias in (
        ("xerscope", "internal", "app"),
        ("oauth2-proxy", "internal", "oauth2"),
        ("pocket-id", "identity", "idp"),
    ):
        assert re.search(rf"{network}:\n\s+aliases: \[{alias}\]", _service(compose, service)), service


def test_caddy_sends_the_browser_host_to_the_app():
    """To an https upstream Caddy sets Host to the upstream (app:8501). Streamlit refuses a WebSocket
    whose Origin is not that Host ("disallowed Origin or Host header"): the page loaded, its
    _stcore/stream got 403 and Streamlit retried forever. The app's proxy sends the configured name,
    never the client's own Host header ({host}), which a non-browser client chooses."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    block = re.search(r"reverse_proxy https://app:8501 \{(.*?)\n            \}", caddy, re.S)
    assert block and re.search(r"^\s+header_up Host \{\$XERSCOPE_HOST\}", block.group(1), re.M)
    assert "header_up Host {host}" not in caddy
    assert re.search(
        r"^\s+XERSCOPE_HOST: \$\{XERSCOPE_HOST:\?",
        _service((ROOT / "deploy" / "compose.yaml").read_text(), "caddy"),
        re.M,
    )


def test_caddy_error_log_redacts_the_secret_prefix():
    """The site's log block filters access logs only; proxy errors go to the default logger
    with the request line, so the global log block filters it too."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    global_block = caddy[caddy.index("{") : caddy.index(":8080")]
    assert "log {" in global_block and "format filter" in global_block
    assert "request>uri multi_regexp {\n                regexp {$XERSCOPE_PATH} <prefix>" in global_block
    assert "request>headers>Referer regexp {$XERSCOPE_PATH} <prefix>" in global_block
    # the header Caddy sets for oauth2-proxy holds the address asked, a callback's code and state included
    forwarded = global_block[global_block.index("request>headers>X-Forwarded-Uri multi_regexp {") :]
    assert (
        "regexp {$XERSCOPE_PATH} <prefix>" in forwarded and "regexp ([?&](code|state)=)[^&]* ${1}REDACTED" in forwarded
    )


def test_tailscale_key_is_optional_once_the_node_exists():
    """TS_AUTH_ONCE: the key is read on the first start only, so it can leave the host afterwards."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert "TS_AUTHKEY: ${TS_AUTHKEY:-}" in compose and 'TS_AUTH_ONCE: "true"' in compose


def test_funnel_stack_bounds_what_it_takes_from_the_host():
    """A memory and a PID cap per container and bounded tmpfs, so the app cannot starve the host."""
    c = (ROOT / "deploy" / "compose.yaml").read_text()
    assert c.count("mem_limit:") == 10 and c.count("pids_limit:") == 10
    assert "mem_limit: ${XERSCOPE_MEM_LIMIT:-2g}" in c
    tmpfs = re.findall(r"^\s+- (/[\w/]+)(\S*)", c, re.M)  # tmpfs entries are the only "- /path" list items
    assert len(tmpfs) == 12 and all("size=" in opts for _, opts in tmpfs), tmpfs
    assert c.count("read_only: true") == 10  # tailscaled writes its socket to tmpfs, its state to the volume
    assert "- /var/run/tailscale:" in c  # the CLI's default socket path (containerboot symlinks it there)


def test_remote_debug_page_follows_the_env_file_and_is_off_by_default():
    """Compose reads .env only for the ${...} of the compose file: a variable the app reads reaches
    the container only through its environment block. XERSCOPE_DEBUG_PAGE=1 in .env then shows the
    Debug page on the locked instance; left unset, it stays off."""
    c = (ROOT / "deploy" / "compose.yaml").read_text()
    app = c[c.index("\n  xerscope:") :]
    assert re.search(r"^\s+XERSCOPE_DEBUG_PAGE: \$\{XERSCOPE_DEBUG_PAGE:-\}", app, re.M)
    assert re.search(r"^# XERSCOPE_DEBUG_PAGE=1\b", (ROOT / "deploy" / ".env.example").read_text(), re.M)


def test_remote_load_workers_follow_the_env_file_and_default_to_one():
    """Each worker process holds one export while it reads it (about 1 GB parsed for a 40 MB export,
    docs/deploy.md §7), inside the app's memory cap: under the default 2 GB cap the remote app reads
    one file at a time. XERSCOPE_LOAD_WORKERS in .env raises it, with XERSCOPE_MEM_LIMIT."""
    c = (ROOT / "deploy" / "compose.yaml").read_text()
    app = c[c.index("\n  xerscope:") :]
    assert re.search(r"^\s+XERSCOPE_LOAD_WORKERS: \$\{XERSCOPE_LOAD_WORKERS:-1\}", app, re.M)
    assert re.search(r"^# XERSCOPE_LOAD_WORKERS=\d", (ROOT / "deploy" / ".env.example").read_text(), re.M)


def test_remote_app_settings_reach_streamlit():
    """The remote-only settings in deploy/compose.yaml override the packaged config.toml, as the app runs."""
    import os
    import subprocess
    import sys

    c = (ROOT / "deploy" / "compose.yaml").read_text()
    assert 'XERSCOPE_DATA_LOCKED: "true"' in c
    # a company standard (.toml) sits beside the exports: the folder is read-only and mounted already,
    # the XER reader keeps .xer files only and the standards loader .toml files only
    assert "XERSCOPE_STANDARDS: /data" in c
    env = dict(re.findall(r"^\s+(STREAMLIT_[A-Z_]+): \"?([^\"\s#]+)", c, re.M))
    assert env == {
        "STREAMLIT_SERVER_MAX_UPLOAD_SIZE": "1",
        "STREAMLIT_SERVER_MAX_WIDGET_STATE_SIZE": "1",  # MB per message from the browser: a sentence, a click
        "STREAMLIT_CLIENT_SHOW_ERROR_DETAILS": "none",
        "STREAMLIT_SERVER_SSL_CERT_FILE": "/pki/app.crt",  # Caddy dials the app over TLS (ADR-0031)
        "STREAMLIT_SERVER_SSL_KEY_FILE": "/pki/app.key",
    }
    app_dir = ROOT / "src" / "xerscope" / "app"  # `xerscope app` runs Streamlit from here (cli.py)
    shown = subprocess.run(
        [sys.executable, "-m", "streamlit", "config", "show"],
        cwd=app_dir,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "\nmaxUploadSize = 1\n" in shown and '\nshowErrorDetails = "none"\n' in shown
    assert '\nsslCertFile = "/pki/app.crt"\n' in shown and '\nsslKeyFile = "/pki/app.key"\n' in shown
    # a hidden option, not listed by `config show`: `streamlit run` reads it from this variable
    from streamlit.web import cli

    assert "STREAMLIT_SERVER_MAX_WIDGET_STATE_SIZE" in {p.envvar for p in cli.main_run.params}


def test_caddy_security_headers_and_their_ci_check():
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    headers = (
        "Referrer-Policy no-referrer",
        "X-Content-Type-Options nosniff",
        "frame-ancestors 'self'",
        'Strict-Transport-Security "max-age=31536000; includeSubDomains"',
        'Permissions-Policy "camera=(), microphone=(), geolocation=()"',
    )
    for line in headers:
        assert line in caddy, line
    block = caddy[caddy.index("    header {") : caddy.index("    }", caddy.index("    header {"))]
    # a deletion defers the whole block, and deferred ops skip the 401: -Server has its own directive
    assert "-Server" not in block and "    header -Server" in caddy
    assert "header @download >Cache-Control no-store" in caddy and "@download path /media/*" in caddy
    # the page names the hashed JS chunks of the running image and is the only HTML the visitor's browser
    # could keep: never stored, so a reload after an update fetches the new chunk names and nothing of the
    # app survives on a shared computer's disk; the chunks themselves (public code) keep their cache
    assert "@page path / /index.html" in caddy and "header @page >Cache-Control no-store" in caddy
    assert "header @page >Cache-Control no-cache" not in caddy
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()  # the deploy job runs Caddy and reads them
    assert "docker compose up -d tailscale caddy" in wf and "frame-ancestors 'self'" in wf
    assert "Strict-Transport-Security" in wf and "Permissions-Policy" in wf


def test_caddy_logs_keep_no_token_and_no_project_code():
    """Streamlit's WebSocket subprotocol carries its XSRF token and session id, and the tables
    export is named after the project code: both logs drop them."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    assert caddy.count("request>headers>Sec-Websocket-Protocol delete") == 2  # error log and access log
    assert "resp_headers>Content-Disposition delete" in caddy


def test_ci_fails_when_the_secret_prefix_reaches_the_log():
    """In the deploy job's script, bash -e ignores a command inverted with "!" unless it is the
    last one: the prefix check stops the step itself."""
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert 'if grep -q "$XERSCOPE_PATH" caddy.log; then echo "the secret prefix is in Caddy\'s log"; exit 1; fi' in wf
    assert '! grep -q "$XERSCOPE_PATH" caddy.log' not in wf


def test_caddy_marks_the_app_cookie_secure():
    """Streamlit marks its XSRF cookie Secure only when it serves TLS itself (server.sslCertFile).
    The browser's TLS ends in Caddy: Caddy adds the attribute to the cookies the app sets."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    protected = caddy[caddy.index("handle /{$XERSCOPE_PATH}/*") : caddy.index("    handle {")]
    assert 'header >Set-Cookie (.*) "$1; Secure"' in protected  # ">": after the upstream's own headers


def test_caddy_answers_404_on_the_app_routes_the_page_never_asks_for():
    """/_stcore/metrics (session counters) and /_stcore/agent/* (the description of the agent API,
    which is off) are Streamlit routes the page does not call: a signed-in visitor gets 404, anyone
    else the password prompt first."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    protected = caddy[caddy.index("handle /{$XERSCOPE_PATH}/*") : caddy.index("    handle {")]
    assert "@unused path /_stcore/metrics /_stcore/agent/*" in protected
    assert "respond @unused 404" in protected
    assert protected.index("forward_auth") < protected.index("respond @unused 404")  # the sign-in first
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()  # the deploy job asks Caddy for both
    assert "for route in _stcore/metrics _stcore/agent/openapi.json; do" in wf
    assert 'app_get "$XERSCOPE_PATH/$route"' in wf  # without a session: sent to sign in


CSP = (
    "default-src 'self'; connect-src 'self'; "
    "script-src 'self' blob: 'sha256-THxz9J9+wf7rhwR2YkXJoSZ13UCmYyC+3lNDv2+8ugA=' "
    "'sha256-iSYegxzDyHTUnoy2QuvcGAH0Tb/CyB9ZY22CqSvyhAs='; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; worker-src 'self' blob:; "
    "frame-ancestors 'self'; object-src 'none'; base-uri 'none'"
)


def test_caddy_policy_confines_the_page_to_the_site():
    """The browser loads from the app and connects to the app only (OWASP ASVS 5.0.0, 3.4.3): no
    default-src wider than 'self', no host but the app's in connect-src, scripts from the app plus
    the blob: module Streamlit builds for the Gantt component and one inline bootstrap by hash. Read
    headless with Playwright under this policy on ten pages of the demo (Gantt, Plotly charts, tables,
    downloads): no violation and no request to another host."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    directives = dict(part.strip().split(" ", 1) for part in CSP.split(";") if part.strip())
    assert directives["default-src"] == "'self'" and directives["connect-src"] == "'self'"
    assert "'unsafe-eval'" not in CSP and "'unsafe-inline'" not in directives["script-src"]
    assert "http" not in CSP  # no host, no scheme: the site itself only
    assert f'Content-Security-Policy "{CSP}"' in caddy


def test_caddy_policy_hashes_every_inline_script_of_the_installed_streamlit():
    """Streamlit's index.html carries one inline script (window.prerenderReady = false); the policy
    allows it by sha256, so a Streamlit upgrade that changes it fails here before it blanks the page."""
    import hashlib

    import streamlit

    html = (Path(streamlit.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    inline = _inline_scripts(html)
    assert inline, "Streamlit's page no longer has an inline script: drop the hash from the policy"
    for script in inline:
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        assert f"'sha256-{digest}'" in CSP, digest


def _inline_scripts(html: str) -> list[str]:
    """The text of every <script> without a src, as the browser hashes it (the HTML parsed, not grepped)."""
    from html.parser import HTMLParser

    class Scripts(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.found: list[str] = []
            self.inside = False

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            self.inside = tag == "script" and all(name != "src" for name, _ in attrs)
            if self.inside:
                self.found.append("")

        def handle_data(self, data: str) -> None:
            if self.inside:
                self.found[-1] += data

        def handle_endtag(self, tag: str) -> None:
            if tag == "script":
                self.inside = False

    parser = Scripts()
    parser.feed(html)
    return parser.found


@pytest.mark.oracle("standard")
def test_the_policy_allows_the_script_the_oauth2_proxy_build_checks():
    """oauth2-proxy's error page unfolds the refusal's message with one inline script (v7.15.6
    pkg/app/pagewriter/error.html). The policy allows it by sha256 and its build stops on another script:
    both name one hash. signed_in.py opens the page in a browser and reads its console."""
    dockerfile = (ROOT / "deploy" / "oauth2-proxy" / "Dockerfile").read_text()
    pinned = re.search(r"pkg/app/pagewriter/error\.html \| sha256sum.*?\\\n\s*= ([0-9a-f]{64})", dockerfile, re.S)
    digest = base64.b64encode(bytes.fromhex(pinned.group(1))).decode()
    assert f"'sha256-{digest}'" in CSP, digest


@pytest.mark.oracle("standard")
def test_no_page_of_oauth2_proxy_names_its_version():
    """OWASP ASVS 5.0.0 13.4.6: its default footer prints the version; "-" removes the footer."""
    assert "- --footer=- " in _service((ROOT / "deploy" / "compose.yaml").read_text(), "oauth2-proxy")


def test_caddy_policy_forbids_plug_ins_and_base_and_hsts_covers_sub_domains():
    """OWASP ASVS 5.0.0, 3.4.3: the policy holds at least object-src 'none' and base-uri 'none'.
    3.4.1: from level 2 the HSTS policy covers the sub-domains too; without it, a sub-domain answered
    in clear by someone on the network sets a cookie for the app's name before the visit, and
    Streamlit keeps the XSRF token of the cookie a visitor arrives with."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    block = caddy[caddy.index("    header {") : caddy.index("    }", caddy.index("    header {"))]
    assert f'Content-Security-Policy "{CSP}"' in block
    assert 'Strict-Transport-Security "max-age=31536000; includeSubDomains"' in block
    # one value each: a second header line would add a policy or replace the first
    assert caddy.count("Content-Security-Policy") == 1 and caddy.count("Strict-Transport-Security") == 1
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()  # the deploy job reads the exact values
    assert '\\[\\"' + CSP + '\\"\\]' in wf
    assert r"""'"Strict-Transport-Security": \["max-age=31536000; includeSubDomains"\]'""" in wf


def test_caddy_image_carries_the_rate_limit_module_at_pinned_versions():
    """The stock caddy image has no rate_limit: deploy/ runs Caddy built from deploy/caddy/Dockerfile,
    published by image.yml next to the app (ghcr and the Docker Hub copy), at one Caddy release
    and one caddy-ratelimit commit."""
    df = (ROOT / "deploy" / "caddy" / "Dockerfile").read_text()
    froms = [f.split("@")[0] for f in re.findall(r"^FROM (\S+)", df, re.M)]  # tags; the digests: their own test
    assert len(froms) == 2 and froms[0].startswith("caddy:") and froms[0].endswith("-builder"), froms
    assert froms[0].removesuffix("-builder") == froms[1]  # builder and runtime: the same Caddy release
    assert re.search(r"^FROM caddy:\d+\.\d+\.\d+", df, re.M)  # a release, not a moving 2 or latest
    module = re.search(r"--with github\.com/mholt/caddy-ratelimit@(\S+)", df).group(1)
    # a tag or a pseudo-version (one commit), which Go checks against sum.golang.org; never a branch
    assert re.fullmatch(r"v\d+\.\d+\.\d+(-0\.\d{14}-[0-9a-f]{12})?", module), module
    assert "grep -qx http.handlers.rate_limit" in df  # the build fails without the module
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert "image: ${XERSCOPE_CADDY_IMAGE:-ghcr.io/xerscope/xerscope-caddy:" in compose
    assert "XERSCOPE_CADDY_IMAGE=<docker-hub-login>/xerscope-caddy" in (ROOT / "deploy" / ".env.example").read_text()
    image = (ROOT / ".github" / "workflows" / "image.yml").read_text()
    assert "{ image: xerscope-caddy, context: deploy/caddy, file: deploy/caddy/Dockerfile }" in image
    for name in ("tailscale", "oauth2-proxy", "pocket-id"):
        assert f"{{ image: xerscope-{name}, context: deploy/{name}, file: deploy/{name}/Dockerfile }}" in image
    assert compose.count("image: ${XERSCOPE_TAILSCALE_IMAGE:-ghcr.io/xerscope/xerscope-tailscale:") == 2  # both nodes
    assert "image: ${XERSCOPE_OAUTH2_PROXY_IMAGE:-ghcr.io/xerscope/xerscope-oauth2-proxy:latest}" in compose
    assert "image: ${XERSCOPE_POCKET_ID_IMAGE:-ghcr.io/xerscope/xerscope-pocket-id:latest}" in compose
    assert "docker.io/${{ vars.DOCKERHUB_IMAGE_OWNER }}/${{ matrix.image }}" in image  # the Docker Hub fallback
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text()
    for name in ("caddy", "tailscale", "oauth2-proxy", "pocket-id"):
        assert f"directory: /deploy/{name}\n" in dependabot or f"directory: /deploy/{name} " in dependabot, name

    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    block = caddy[caddy.index("rate_limit {") : caddy.index("forward_auth https://")]
    assert "key {client_ip}" in block  # the visitor, from the PROXY header
    assert "ipv6_prefix 64" in block and "events 300" in block and "window 1m" in block
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert 'docker build -t "$XERSCOPE_CADDY_IMAGE" caddy' in wf and "HTTP/1.1 429" in wf


def test_caddy_build_forces_the_fixed_x_net_and_proves_it():
    """Caddy 2.11.9 pins golang.org/x/net v0.60.0 (CVE-2026-97044, fixed in 0.64.0) and
    klauspost/compress 1.20.1 (CVE-2026-116591, fixed in 1.20.2). The image is ours, so the build
    replaces the modules rather than excepting the findings, and fails unless the built binary records
    the replacing versions (go version -m reads the binary's build info)."""
    df = (ROOT / "deploy" / "caddy" / "Dockerfile").read_text()
    for module, floor in (("golang.org/x/net", (0, 64, 0)), ("github.com/klauspost/compress", (1, 20, 2))):
        name = re.escape(module)
        fixed = re.search(rf"--replace {name}={name}@(v\d+\.\d+\.\d+)", df)
        assert fixed and tuple(map(int, fixed.group(1)[1:].split("."))) >= floor, module
        pattern = f"{module}[[:space:]]+{fixed.group(1)}".replace(".", "\\.")  # as the grep spells it
        assert f"go version -m /usr/bin/caddy | grep -Eq '{pattern}'" in df
    assert "go-jose/v4=" not in df  # Caddy 2.11.9 requires v4.1.6 (CVE-2026-116587 fixed): no replace
    assert "grep -Eq 'github\\.com/go-jose/go-jose/v4[[:space:]]+v4\\.1\\.6'" in df
    assert "go version /usr/bin/caddy | grep -q ' go1\\.27\\.5$'" in df  # CVE-2026-97044, fixed in Go 1.27.5


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("name", "base", "source", "binaries"),
    [
        ("tailscale", "tailscale/tailscale:v{}", "go mod download tailscale.com@v{} ", '"/out/$binary"'),
        (
            "oauth2-proxy",
            "quay.io/oauth2-proxy/oauth2-proxy:v{}",
            "go mod download github.com/oauth2-proxy/oauth2-proxy/v7@v{} ",
            "/oauth2-proxy",
        ),
        ("pocket-id", "ghcr.io/pocket-id/pocket-id:v{}-distroless", 'common.Version={}"', "/pocket-id"),
    ],
)
def test_rebuilt_images_compile_their_own_release_with_the_fixed_go_and_x_net(name, base, source, binaries):
    """No release of the three carries Go 1.27.5 and x/net 0.64.0 (CVE-2026-97044): the binaries are compiled
    from the release's source and laid over the release's image. Dependabot bumps the image alone, so two
    different releases are refused; every image is pinned by digest; the build fails on another Go or x/net."""
    df = (ROOT / "deploy" / name / "Dockerfile").read_text()
    froms = re.findall(r"^FROM (\S+)", df, re.M)
    assert all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", image) for image in froms), froms
    release = re.fullmatch(re.escape(base).replace(r"\{\}", r"([\d.]+)"), froms[-1].split("@")[0]).group(1)
    assert source.format(release) in df, release
    assert "go get golang.org/x/net@v0.64.0" in df
    assert f"go version -m {binaries} | grep -Eq 'golang\\.org/x/net[[:space:]]+v0\\.64\\.0'" in df
    assert f"go version {binaries} | grep -q ' go1\\.27\\.5$'" in df
    # published, run and built under one name
    image = (ROOT / ".github" / "workflows" / "image.yml").read_text()
    assert f"{{ image: xerscope-{name}, context: deploy/{name}, file: deploy/{name}/Dockerfile }}" in image
    variable = f"XERSCOPE_{name.upper().replace('-', '_')}_IMAGE"
    assert (
        f"image: ${{{variable}:-ghcr.io/xerscope/xerscope-{name}:latest}}"
        in (ROOT / "deploy" / "compose.yaml").read_text()
    )
    assert f'docker build -t "${variable}" {name}' in (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert f"directory: /deploy/{name} " in (ROOT / ".github" / "dependabot.yml").read_text()


@pytest.mark.oracle("property")
def test_pocket_id_is_compiled_from_one_commit_for_its_pages_and_its_server():
    """The pages embedded in the binary and the server come from the same commit, by its full hash (a tag moves)."""
    df = (ROOT / "deploy" / "pocket-id" / "Dockerfile").read_text()
    commits = re.findall(r"^ADD .*https://github\.com/pocket-id/pocket-id\.git#(\S+) \.$", df, re.M)
    assert len(commits) == 2 and len(set(commits)) == 1 and re.fullmatch(r"[0-9a-f]{40}", commits[0]), commits
    assert "install --frozen-lockfile" in df  # npm packages from the release's lock file


@pytest.mark.oracle("property")
def test_pocket_id_pages_are_built_with_the_fixed_axios_and_say_so():
    """Pocket ID 2.19.3 locks axios 1.20.0 (CVE-2026-139876, fixed in 1.21.0). The build raises it in the lock
    file with its sha512, fails unless the list of packages it wrote names the fixed one, and ships that list
    over the release's, which would still name the old one."""
    df = (ROOT / "deploy" / "pocket-id" / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"-e 's\|sha512-[\w+/]{86}==\|sha512-[\w+/]{86}==\|'", df)
    assert "grep -q 'pkg:npm/axios@1\\.21\\.0' frontend.cdx.json" in df
    runtime = df[df.rindex("\nFROM ") :]
    assert "COPY --from=pages /app/frontend.cdx.json /usr/share/doc/pocket-id/frontend.cdx.json" in runtime


def test_base_images_pinned_by_digest():
    df = (ROOT / "Dockerfile").read_text()
    froms = re.findall(r"^FROM (\S+)", df, re.M)
    assert len(froms) == 3 and all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", f) for f in froms), froms


@pytest.mark.oracle("property")
def test_dockerfile_frontend_is_pinned_by_digest():
    """The `# syntax=` line makes BuildKit pull the program that reads the Dockerfile: it is one
    release and its digest, the same in the five published images, never a tag alone (ADR-0026)."""
    import subprocess

    published = [ROOT / "Dockerfile", *sorted((ROOT / "deploy").glob("*/Dockerfile"))]
    assert len(published) == 5
    frontends = [path.read_text().splitlines()[0] for path in published]
    pinned = r"# syntax=docker/dockerfile:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}"
    assert all(re.fullmatch(pinned, frontend) for frontend in frontends), frontends
    assert len(set(frontends)) == 1, frontends
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    for name in tracked:  # no other tracked file names a frontend by tag alone
        if Path(name).name.startswith("Dockerfile"):
            directives = re.findall(r"^#\s*syntax\s*=.*$", (ROOT / name).read_text(), re.M | re.I)
            assert all(re.fullmatch(pinned, directive) for directive in directives), (name, directives)


@pytest.mark.oracle("property")
def test_build_backend_is_pinned_with_hashes_in_the_lockfile():
    """The wheel of the image is built by hatchling: its release is exact in `build-system.requires`,
    every build constraint is one release with a sha256, uv.lock records the same list, and the
    Dockerfile's build refuses a build dependency without a hash (ADR-0026)."""
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    (backend,) = project["build-system"]["requires"]
    assert re.fullmatch(r"hatchling==\d+\.\d+\.\d+", backend), backend
    constraints = project["tool"]["uv"]["build-constraint-dependencies"]
    assert all(isinstance(constraint, dict) for constraint in constraints), constraints
    assert backend in [constraint["requirement"] for constraint in constraints]
    expected = []
    for constraint in constraints:
        name, version = re.fullmatch(r"([\w-]+)(==[\w.]+)", constraint["requirement"]).groups()
        assert constraint["hashes"], constraint
        assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", digest) for digest in constraint["hashes"]), constraint
        expected.append({"name": name, "specifier": version, "hashes": constraint["hashes"]})
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    locked = {constraint["name"]: constraint for constraint in lock["manifest"]["build-constraints"]}
    assert locked == {constraint["name"]: constraint for constraint in expected}
    builds = re.findall(r"uv sync --locked .*--no-editable.*", (ROOT / "Dockerfile").read_text())
    assert len(builds) == 1 and "--require-build-hashes" in builds[0], builds


def test_no_scan_exception_is_kept_and_the_derived_images_carry_their_fixes():
    """No Trivy exception file in the repository and no scan is handed one: a finding with a fix fails
    its scan. Tailscale and Trivy publish no rebuilt image of a release, so each is built here over its
    release pinned by digest, with the Alpine packages named by a CVE comment upgraded over it. scan.sh
    builds the Trivy it runs from that Dockerfile and keeps git from running in it."""
    assert sorted({*ROOT.glob("**/*.trivyignore*"), *ROOT.glob("**/.trivyignore*")}) == []
    workflows = {p.name: p.read_text() for p in (ROOT / ".github" / "workflows").glob("*.yml")}
    assert "trivyignore" not in "".join(workflows.values())
    assert "--ignorefile" not in "".join(workflows.values())  # scan.sh alone hands a file to Trivy
    scans = [
        line.strip()
        for w in workflows.values()
        for line in w.splitlines()
        if line.strip().startswith("run: .github/trivy/scan.sh")
    ]
    assert len(scans) == 8, scans  # tests.yml: six images; scanner.yml: Trivy itself, the images the host pulls
    assert all(len(scan.split("#")[0].split()) == 3 for scan in scans), scans  # scan.sh IMAGE, no second argument
    for folder, release in (
        (ROOT / "deploy" / "tailscale", "tailscale/tailscale"),
        (ROOT / ".github" / "trivy", "ghcr.io/aquasecurity/trivy"),
    ):
        df = (folder / "Dockerfile").read_text()
        base = re.findall(r"^FROM (\S+)", df, re.M)[-1]  # the image shipped, after a build stage if any
        assert re.fullmatch(re.escape(release) + r":v?[\d.]+@sha256:[0-9a-f]{64}", base), base
        (upgrade,) = re.findall(r"^RUN apk upgrade --no-cache ([\w -]+?) \\$", df, re.M)
        for package in upgrade.split():
            assert re.search(rf"^#\s+.*\b{re.escape(package)}\b.*: CVE-\d{{4}}-\d+", df, re.M), (
                f"{package}: no CVE comment"
            )
    script = (ROOT / ".github" / "trivy" / "scan.sh").read_text()
    assert 'docker build -q -t "$trivy" "$(dirname "$0")"' in script and "trivy=xerscope-trivy:pinned" in script
    assert "--exit-code 0" in script and script.index("--exit-code 0") < script.index("--exit-code 1")
    (listing,) = [x for x in script.splitlines() if "--exit-code 0" in x]
    assert "ignore" not in listing and script.count("--ignorefile") == 1  # the listing takes no exception
    (container,) = [line for line in script.splitlines() if line.startswith("run() {")]
    assert "-v /dev/null:/usr/bin/git:ro" in container, container


def _bash() -> str:
    """bash, and on Windows the one of Git: the first ``bash`` there is the launcher of a Linux subsystem."""
    import shutil
    import sys

    if sys.platform != "win32":
        return "bash"
    return str(Path(shutil.which("git")).parents[1] / "bin" / "bash.exe")


@pytest.mark.parametrize(
    ("listed", "code"),
    [
        ("CVE-2026-78661 HIGH\nCVE-2026-124709 HIGH\nCVE-2026-107494 HIGH\nCVE-2026-140044 HIGH", 0),
        ("CVE-2026-78661 HIGH\nCVE-2026-124709 HIGH\nCVE-2026-107494 HIGH", 1),  # one gone: its entry must go too
        ("no finding", 1),
    ],
)
def test_scan_refuses_an_exception_whose_finding_is_gone(tmp_path, listed, code):
    """scan.sh with an exception file exits 1 when the listing of the image no longer holds the
    excepted finding, any of them: the exception goes with the image bump that fixes it. The repository
    keeps no such file: this one is written for the test. docker is replaced by a script that prints
    the listing; Trivy itself is not run here."""
    import os
    import subprocess

    exceptions = tmp_path / "exceptions.yaml"
    entries = [f"  - id: {cve}" for cve in ("CVE-2026-78661", "CVE-2026-124709", "CVE-2026-107494", "CVE-2026-140044")]
    exceptions.write_text("\n".join(["vulnerabilities:", *entries]) + "\n", newline="\n")
    fake = tmp_path / "bin" / "docker"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\ncase "$*" in *"--exit-code 0"*) echo "{listed}";; esac\n', newline="\n")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path)}
    cmd = [_bash(), ".github/trivy/scan.sh", "image:tag", exceptions.as_posix()]
    out = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert out.returncode == code, out.stdout + out.stderr
    assert ("is no longer found in image:tag: delete the entry" in out.stdout) == bool(code)


def test_deploy_images_are_scanned_on_pull_requests():
    """A Dependabot bump of Caddy, Tailscale, oauth2-proxy or Pocket ID is scanned before it is merged: the
    deploy job runs on pull requests and no scan step is skipped there."""
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    deploy = wf[wf.index("\n  deploy:") :]
    for image in ("Caddy", "Tailscale", "oauth2-proxy", "Pocket ID"):
        step = deploy[deploy.index(f"- name: Known vulnerabilities in the {image} image") :]
        step = step[: step.index("- name:", 1)]
        assert ".github/trivy/scan.sh" in step and "pull_request" not in step, step
    assert "if:" not in deploy[: deploy.index("steps:")]  # the job itself runs on every event


@pytest.mark.oracle("standard")
def test_the_trivy_of_the_ci_is_compiled_from_its_release_with_the_fixed_go_and_x_net():
    """No Trivy release carries Go 1.27.5 and x/net 0.64.0 (CVE-2026-97044): like the images of the stack, it is
    compiled from the release whose image it is laid over; the build fails on another Go or x/net."""
    df = (ROOT / ".github" / "trivy" / "Dockerfile").read_text(encoding="utf-8")
    froms = re.findall(r"^FROM (\S+)", df, re.M)
    assert all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", image) for image in froms), froms
    release = re.search(r"^ARG VERSION=(\S+)$", df, re.M).group(1)
    assert froms[0].startswith("golang:1.27.5-") and froms[-1].startswith(f"ghcr.io/aquasecurity/trivy:{release}@")
    assert "go get github.com/aquasecurity/trivy@v${VERSION} golang.org/x/net@v0.64.0" in df
    assert "go version /out/trivy | grep -q ' go1\\.27\\.5$'" in df
    assert "go version -m /out/trivy | grep -Eq 'golang\\.org/x/net[[:space:]]+v0\\.64\\.0'" in df


def test_trivy_is_pinned_by_digest_and_proposed_a_week_after_release():
    """CI scans with one Trivy release, pinned by digest in .github/trivy/Dockerfile and bumped by
    Dependabot after a 7-day cooldown (Trivy's compromised March 2026 releases were withdrawn
    within hours, GHSA-69fq-xp46-6x23). No Trivy GitHub Action runs: they were part of that
    compromise. The image goes to Trivy as a tar, never with the Docker socket."""
    pin = (ROOT / ".github" / "trivy" / "Dockerfile").read_text()
    image = re.findall(r"^FROM (\S+)", pin, re.M)[-1]  # the image run is Trivy's, by digest
    assert re.fullmatch(r"ghcr\.io/aquasecurity/trivy:[\d.]+@sha256:[0-9a-f]{64}", image), image
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text()
    entry = dependabot[dependabot.index("directory: /.github/trivy") :]
    entry = entry[: entry.find("- package-ecosystem") if "- package-ecosystem" in entry else len(entry)]
    days = re.search(r"default-days: (\d+)", entry)
    assert days and int(days.group(1)) >= 7, entry
    workflows = {p.name: p.read_text() for p in (ROOT / ".github" / "workflows").glob("*.yml")}
    assert not any("aquasecurity/trivy-action" in w or "setup-trivy" in w for w in workflows.values())
    scans = workflows["tests.yml"].count(".github/trivy/scan.sh")
    assert scans == 6  # the app, Caddy, Tailscale, oauth2-proxy, Pocket ID, the session store
    script = (ROOT / ".github" / "trivy" / "scan.sh").read_text()
    assert "docker save" in script and "--input" in script and "docker.sock" not in script
    assert "--exit-code 1" in script and "--ignore-unfixed" in script and "HIGH,CRITICAL" in script


def test_the_pinned_trivy_is_scanned_every_day():
    """New CVEs land without a push: the Trivy CI uses is scanned with itself every day and on any
    change to its pin. A finding there allows a bump before the cooldown ends."""
    wf = (ROOT / ".github" / "workflows" / "scanner.yml").read_text()
    assert re.search(r"cron: \"\d+ \d+ \* \* \*\"", wf)  # daily
    assert "permissions:\n  contents: read" in wf and "persist-credentials: false" in wf
    assert ".github/trivy/**" in wf and "run: .github/trivy/scan.sh xerscope-trivy:pinned" in wf
    script = (ROOT / ".github" / "trivy" / "scan.sh").read_text()  # the image scanned is the one scan.sh runs
    assert script.index('docker build -q -t "$trivy"') < script.index('docker image inspect "$image"')


def test_the_published_images_are_scanned_every_day():
    """The images the host pulls are scanned by the daily scanner run with the same pinned Trivy, so a
    CVE published after the last push is seen the next day. The ghcr packages are private: the job
    logs in with the workflow's token, which may read packages and nothing more."""
    wf = (ROOT / ".github" / "workflows" / "scanner.yml").read_text()
    job = wf[wf.index("\n  published:") :]
    assert "if: github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'" in job
    names = ("", "-caddy", "-tailscale", "-oauth2-proxy", "-pocket-id")
    images = [f"ghcr.io/xerscope/xerscope{name}" for name in names]
    assert re.findall(r"^          - (\S+):latest$", job, re.M) == images
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    store = re.search(r"\$\{XERSCOPE_SESSIONS_IMAGE:-(\S+@sha256:[0-9a-f]{64})\}", compose).group(1)
    assert f"          - {store}\n" in job  # upstream's image: the digest compose.yaml pins
    assert 'run: .github/trivy/scan.sh "$IMAGE"' in job and "IMAGE: ${{ matrix.image }}" in job
    permissions = job[job.index("    permissions:") : job.index("    strategy:")]
    assert re.findall(r"^      (\w[\w-]*): (\w+)", permissions, re.M) == [("contents", "read"), ("packages", "read")]
    login = job[job.index("- uses: docker/login-action@") : job.index("- name: Known vulnerabilities")]
    assert re.search(r"docker/login-action@[0-9a-f]{40} # v", login) and "registry: ghcr.io" in login
    assert "password: ${{ secrets.GITHUB_TOKEN }}" in login
    # the tags scanned are the ones pulled
    assert all(f"{image}:latest}}" in compose for image in images)


def test_schedules_stay_out_of_git():
    """Real exports never reach the public repository: the folders the compose files read and
    every .xer are ignored, and CI fails on a tracked one."""
    import subprocess

    probes = ["exports/a.xer", "deploy/a.xer", "a.XER", "data/a.xer", "export/a.csv"]
    out = subprocess.run(["git", "check-ignore", *probes], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert out.split() == probes
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert not re.search(r"\.(xer|parquet|xlsx?|csv)$", tracked, re.I | re.M)
    assert "git ls-files | grep -iE" in (ROOT / ".github" / "workflows" / "tests.yml").read_text()


def _workflow(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def _uses(workflow: str) -> list[str]:
    return [line for line in workflow.splitlines() if "uses:" in line]


def test_published_images_carry_provenance_sbom_and_an_attestation():
    """SLSA provenance and an SBOM from BuildKit, a GitHub build attestation of the digest, with the
    permissions those need and no more (AUDIT-DEP-02)."""
    wf = (ROOT / ".github" / "workflows" / "image.yml").read_text()
    assert "provenance: mode=max" in wf and "sbom: true" in wf
    assert "actions/attest-build-provenance@" in wf
    assert "subject-digest: ${{ steps.build.outputs.digest }}" in wf and "push-to-registry: true" in wf
    assert "subject-name: ghcr.io/xerscope/${{ matrix.image }}" in wf  # lowercase, the name ghcr.io serves
    job = wf[wf.index("  publish:") :]
    perms = job[job.index("permissions:") : job.index("steps:")]
    assert set(re.findall(r"^\s+([\w-]+): (read|write)", perms, re.M)) == {
        ("contents", "read"),
        ("packages", "write"),
        ("id-token", "write"),
        ("attestations", "write"),
    }
    assert re.search(r"^permissions:\n  contents: read\n\n", wf, re.M)  # the workflow default stays read-only
    for line in _uses(wf):
        assert re.search(r"@[0-9a-f]{40} # v", line), line
    # the caller grants exactly these to the called workflow (a called job gets no more than its caller's)
    tests = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    publish = tests[tests.index("\n  publish:") :]
    granted = publish[publish.index("permissions:") : publish.index("uses:")]
    assert set(re.findall(r"^\s+([\w-]+): (read|write)", granted, re.M)) == {
        ("contents", "read"),
        ("packages", "write"),
        ("id-token", "write"),
        ("attestations", "write"),
    }
    # a release tag publishes an immutable version tag next to latest and the commit tag (AUDIT-DEP-01),
    # once its tests run passed: tests.yml runs on a push of main or of a v* tag and calls image.yml
    assert 'branches: [main]\n    tags: ["v*"]' in tests
    assert "type=semver,pattern={{version}}" in wf and "type=sha" in wf
    assert "type=raw,value=latest,enable={{is_default_branch}}" in wf


def test_codeql_and_scorecard_run_pinned_with_minimal_permissions():
    """SAST and the Scorecard measure (AUDIT-DEP-04): on main, weekly, every action pinned by commit,
    the job writing security events only; the Scorecard result is not published."""
    codeql = (ROOT / ".github" / "workflows" / "codeql.yml").read_text()
    scorecard = (ROOT / ".github" / "workflows" / "scorecard.yml").read_text()
    for wf in (codeql, scorecard):
        assert "branches: [main]" in wf and re.search(r"^\s+- cron: \"", wf, re.M)
        assert "security-events: write" in wf and "persist-credentials: false" in wf
        assert "pull_request_target" not in wf and "write-all" not in wf
        assert not re.search(r"^\s+(contents|packages|actions|checks|pull-requests|issues): write", wf, re.M)
        for line in _uses(wf):
            assert re.search(r"@[0-9a-f]{40} # v", line), line
    assert "pull_request:" in codeql and "languages: python" in codeql
    assert "github/codeql-action/init@" in codeql and "github/codeql-action/analyze@" in codeql
    assert "id-token: write" not in codeql
    assert "ossf/scorecard-action@" in scorecard and "publish_results: false" in scorecard
    assert "id-token: write" not in scorecard and "github/codeql-action/upload-sarif@" in scorecard
    assert "if: github.repository == 'Xerscope/xerscope'" in scorecard  # no run on a fork
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text()
    assert "package-ecosystem: github-actions" in dependabot  # the pins move with Dependabot, not by hand


def test_caddy_image_runs_as_an_ordinary_user_without_file_capability():
    """Caddy listens on 127.0.0.1:8080: no root, no capability. The builder image sets XCADDY_SETCAP=1
    (xcaddy then gives the binary cap_net_bind_service); the build turns it off, fails if the copied
    binary carries a capability, and the image's last instruction sets its user."""
    df = (ROOT / "deploy" / "caddy" / "Dockerfile").read_text()
    assert "RUN XCADDY_SETCAP=0 xcaddy build " in df
    assert 'RUN capabilities=$(getcap /usr/bin/caddy) && [ -z "$capabilities" ]' in df
    instructions = [line for line in df.splitlines() if line and not line.startswith(("#", " "))]
    assert instructions[-1] == "USER 65532:65532", instructions[-1]
    assert df.count("\nUSER ") == 1  # set once, after the RUN lines that need root (apk upgrade)
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert 'for image in "$XERSCOPE_CADDY_IMAGE" "$XERSCOPE_OAUTH2_PROXY_IMAGE"' in wf  # read in the CI job


def test_caddy_base_images_pinned_by_digest():
    """deploy/caddy/Dockerfile pins its two caddy bases by digest like the app's Dockerfile (AUDIT-DEP-01);
    Dependabot (docker ecosystem, /deploy/caddy) bumps tag and digest together."""
    df = (ROOT / "deploy" / "caddy" / "Dockerfile").read_text()
    froms = re.findall(r"^FROM (\S+)", df, re.M)
    assert len(froms) == 2 and all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", f) for f in froms), froms
    assert froms[0].split("@")[0].removesuffix("-builder") == froms[1].split("@")[0]
    assert froms[0].split("@")[1] != froms[1].split("@")[1]  # two images, two digests


def test_deployment_documents_immutable_image_refs_and_the_key_check():
    """compose keeps :latest as the first-start default only; the guide pins a release and its digest,
    says how a release is cut and how to check TS_AUTHKEY left the container (AUDIT-DEP-01, -03)."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8")
    # one :latest default per image reference: the app, lexicon-init and issuer-keys (its image), the two Caddys,
    # the two Tailscale nodes, oauth2-proxy and Pocket ID
    assert compose.count(":latest}") == 9 and "docs/deploy.md §7" in compose
    env = (ROOT / "deploy" / ".env.example").read_text(encoding="utf-8")
    assert "XERSCOPE_IMAGE=ghcr.io/xerscope/xerscope:1.0.0-rc.1@sha256:<digest>" in env
    assert "XERSCOPE_CADDY_IMAGE=ghcr.io/xerscope/xerscope-caddy:1.0.0-rc.1@sha256:<digest>" in env
    assert "XERSCOPE_TAILSCALE_IMAGE=ghcr.io/xerscope/xerscope-tailscale:1.0.0-rc.1@sha256:<digest>" in env
    assert "XERSCOPE_OAUTH2_PROXY_IMAGE=ghcr.io/xerscope/xerscope-oauth2-proxy:1.0.0-rc.1@sha256:<digest>" in env
    assert "XERSCOPE_POCKET_ID_IMAGE=ghcr.io/xerscope/xerscope-pocket-id:1.0.0-rc.1@sha256:<digest>" in env
    guide = (ROOT / "docs" / "deploy.md").read_text(encoding="utf-8")
    assert "### Pinning and upgrading the image" in guide
    assert "docker buildx imagetools inspect ghcr.io/xerscope/xerscope:1.0.0-rc.1" in guide
    assert "docker-content-digest" in guide
    # The signer is the reusable workflow image.yml (gh attestation verify --help), named in GitHub's own case.
    assert (
        "gh attestation verify oci://ghcr.io/xerscope/xerscope@sha256:<digest> --repo Xerscope/Xerscope "
        "--signer-workflow Xerscope/Xerscope/.github/workflows/image.yml"
    ) in guide
    assert "git tag v1.0.0-rc.1" in guide and "CHANGELOG.md" in guide
    assert "docker inspect <tailscale-container> --format '{{.Config.Env}}'" in guide
    assert not re.search(r"tskey-auth-[A-Za-z0-9]{4}", guide)  # placeholders only
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert changelog.startswith("# Changelog") and "## [Unreleased]" in changelog and "## [1.0.0-rc.1]" in changelog
    assert re.search(r"https://keepachangelog\.com/", changelog)  # the format it follows, linked
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "git tag `v1.0.0-rc.1`" in readme and "CHANGELOG.md" in readme


def test_nothing_in_src_reaches_the_network():
    """No outbound code in src/: the deployed app and the CLI reach nothing."""
    outbound = re.compile(r"^\s*(import|from)\s+(urllib|socket|http\.client|requests|httpx|aiohttp|websocket)")
    offenders = {}
    for path in (ROOT / "src" / "xerscope").rglob("*.py"):
        lines = [n for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if outbound.match(line)]
        if lines:
            offenders[path.relative_to(ROOT).as_posix()] = lines
    assert not offenders, offenders
    c = (ROOT / "deploy" / "compose.yaml").read_text()
    assert re.search(r"^  internal:\n\s+internal: true", c, re.M)


def _service(compose: str, name: str) -> str:
    """The block of one service of a compose file, its comments included."""
    start = re.search(rf"\n  {name}:[ \t]*(#.*)?\n", compose).start()
    end = re.search(r"\n(  \S|\S)", compose[start + 1 :])
    return compose[start : start + 1 + end.start()] if end else compose[start:]


LEXICON = "${XERSCOPE_LEXICON_DIR:-./lexicon}"


def test_the_app_reads_the_host_lexicon_and_writes_nothing_in_it():
    """The lexicon folder lives on the host, read-only in the app; the app starts on its own, with
    the last generated/ (or none)."""
    app = _service((ROOT / "deploy" / "compose.yaml").read_text(), "xerscope")
    assert re.search(r"^\s+XERSCOPE_LEXICON: /lexicon\s", app, re.M)
    mounts = re.findall(r"^\s+- (\$\{XERSCOPE_LEXICON_DIR[^\s#]+)", app, re.M)
    assert mounts == [f"{LEXICON}:/lexicon:ro"]
    assert "depends_on" not in app and "lexicon-init" not in app


def test_the_lexicon_init_service_is_sealed():
    """lexicon-init runs `xerscope lexicon build` on demand only (a profile: `up` leaves it out,
    `docker compose run --rm lexicon-init` runs it, docs/deploy.md §10): the exports read-only,
    the lexicon read-only but for generated/ (rewritten), no network, no
    capability, read-only root, the app's user, no restart."""
    remote = (ROOT / "deploy" / "compose.yaml").read_text()
    init = _service(remote, "lexicon-init")
    assert re.search(r"^\s+profiles: \[lexicon\]", init, re.M)
    assert "docker compose run --rm lexicon-init" in (ROOT / "docs" / "deploy.md").read_text(encoding="utf-8")
    assert "image: ${XERSCOPE_IMAGE:-ghcr.io/xerscope/xerscope:latest}" in init  # the app's own image
    assert 'command: ["lexicon", "build", "/data", "--out", "/lexicon"]' in init
    assert 'user: "${XERSCOPE_UID:-65532}:${XERSCOPE_GID:-65532}"' in init
    assert "network_mode: none" in init and "networks:" not in init and "ports:" not in init
    assert "read_only: true" in init and "cap_drop: [ALL]" in init and "cap_add" not in init
    assert 'security_opt: ["no-new-privileges:true"]' in init
    assert 'restart: "no"' in init and "disable: true" in init  # the image's healthcheck polls the app's port
    assert re.search(r"^\s+mem_limit: \$\{XERSCOPE_MEM_LIMIT:-2g\}", init, re.M) and "pids_limit:" in init
    mounts = re.findall(r"^\s+- (\S+:/(?:data|lexicon)\S*)", init, re.M)
    assert mounts == [
        "${XERSCOPE_EXPORTS:-../exports}:/data:ro",
        f"{LEXICON}:/lexicon:ro",
        f"{LEXICON}/generated:/lexicon/generated",
    ]
    writable = [m for m in mounts if not m.endswith(":ro")]
    assert writable == [f"{LEXICON}/generated:/lexicon/generated"]


def test_the_compose_file_is_valid_for_docker_compose(tmp_path):
    import os
    import shutil
    import subprocess

    if not shutil.which("docker"):
        pytest.skip("docker CLI not installed")
    env = {
        **os.environ,  # Windows finds the compose plugin through its own variables
        "XERSCOPE_PATH": "p",
        "XERSCOPE_AUTH_PATH": "a",
        "XERSCOPE_OIDC_CLIENT_ID": "c",
        "XERSCOPE_HOST": "xerscope.t.ts.net",
        "XERSCOPE_AUTH_HOST": "xerscope-auth.t.ts.net",
    }
    done = subprocess.run(
        [
            *("docker", "compose", "-f", str(ROOT / "deploy" / "compose.yaml")),
            *("--profile", "lexicon", "config", "--format", "json"),
        ],
        capture_output=True,
        text=True,
        env={**env, "HOME": str(tmp_path)},
        check=False,
    )
    if "unknown command" in done.stderr or "is not a docker command" in done.stderr:
        pytest.skip("docker compose plugin not installed")
    assert done.returncode == 0, done.stderr
    import json

    services = json.loads(done.stdout)["services"]
    init, app = services["lexicon-init"], services["xerscope"]
    assert init["network_mode"] == "none" and init["read_only"] and init["cap_drop"] == ["ALL"]
    writable = sorted(v["target"] for v in init["volumes"] if not v.get("read_only"))
    assert writable == ["/lexicon/generated"]
    assert all(v.get("read_only") for v in app["volumes"])
    assert init["profiles"] == ["lexicon"] and "lexicon-init" not in app.get("depends_on", {})


def test_no_lexicon_file_goes_into_the_image():
    """The build context is src/ (.dockerignore); no file under src/xerscope holds lexicon
    tables, whatever its name: every *.toml there is a standard, a report
    layout (its two tables only), Streamlit's config or the built-in titles of a Dalux export
    (ADR-0035), which hold no word of a project."""
    import tomllib

    package = ROOT / "src" / "xerscope"
    for path in package.rglob("*.toml"):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        assert not {"group", "refuse", "suggestion"} & set(data), path
        known = path.name == "config.toml" or path == package / "dalux" / "columns.toml"
        is_layout = path.parent == package / "report" / "layouts" and set(data) == {"report", "section"}
        assert "standard" in data or is_layout or known, path
    ignore = (ROOT / ".dockerignore").read_text().splitlines()
    assert [x for x in ignore if x.startswith("!")] == ["!pyproject.toml", "!uv.lock", "!README.md", "!src/"]


# ADR-0031: per-reader passkeys through Pocket ID and oauth2-proxy. Expected values come from the text of
# OWASP ASVS 5.0.0 (tag v5.0.0) and from the source of the pinned releases, cited in each docstring.


def _flags(service: str) -> dict[str, str]:
    """The --name=value flags of a service's command list in deploy/compose.yaml."""
    block = _service((ROOT / "deploy" / "compose.yaml").read_text(), service)
    return dict(re.findall(r"^\s+- --([\w-]+)=(\S+)", block, re.M))


@pytest.mark.oracle("standard")
def test_oauth2_proxy_signs_readers_in_with_pkce_nonce_and_an_absolute_session():
    """ASVS 10.2.1 (PKCE), 10.5.1 (nonce; oauth2-proxy's insecure_oidc_skip_nonce defaults to true),
    10.5.3 (the issuer checked: never insecure-oidc-skip-issuer-verification), 7.3.2 (cookie_refresh=0
    keeps the sign-in time in the signed cookie, pkg/middleware/stored_session.go of v7.15.6 resets it
    on a refresh only), 3.3.1-3.3.4 (cookie attributes), 7.4.2 (the readers file is reread on change and
    checked on every request, validator.go and oauthproxy.go getAuthenticatedSession)."""
    flags = _flags("oauth2-proxy")
    expected = {
        "provider": "oidc",
        "code-challenge-method": "S256",
        "force-code-challenge-method": "S256",  # discovery is skipped, so the method is not discovered
        "insecure-oidc-skip-nonce": "false",
        "prompt": "login",
        "cookie-name": "__Host-xerscope",  # __Host-: Secure, Path=/, no Domain (ASVS 3.3.3)
        "cookie-secure": "true",
        "cookie-httponly": "true",
        "cookie-samesite": "lax",
        "cookie-expire": "8h",
        "cookie-refresh": "0",
        "authenticated-emails-file": "/readers/emails.txt",
        "oidc-email-claim": "sub",  # the file lists subs, and the app keys on the sub (ASVS 10.5.2)
        "skip-oidc-discovery": "true",
        "provider-ca-file": "/pki/ca.crt",
        "tls-min-version": "TLS1.3",
        "upstream": "static://202",
        "show-debug-on-error": "false",
        "request-logging": "false",  # its request line holds the prefix and the callback's code (ASVS 16.2.5)
    }
    assert {name: flags.get(name) for name in expected} == expected
    assert flags["oidc-issuer-url"].startswith("https://${XERSCOPE_AUTH_HOST")  # the public issuer, checked
    assert flags["redeem-url"].startswith("https://idp:1411/") and flags["oidc-jwks-url"].startswith(
        "https://idp:1411/"
    )
    for absent in (
        "insecure-oidc-skip-issuer-verification",
        "skip-auth-route",
        "skip-auth-regex",
        "trusted-ip",
        "ssl-insecure-skip-verify",
        "cookie-domain",
        "whitelist-domain",
        "pass-access-token",
    ):
        assert absent not in flags, absent  # each one bypasses or weakens a check
    assert "cookie-secret" not in flags and "client-secret" not in flags  # files only (the -file flags)
    assert flags["cookie-secret-file"].startswith("/run/secrets/") and flags["client-secret-file"].startswith(
        "/run/secrets/"
    )


@pytest.mark.oracle("standard")
def test_oauth2_proxy_trusts_caddy_alone_and_pocket_id_caddy_auth_alone():
    """CVE-2026-76835: with --trusted-proxy-ip unset, oauth2-proxy trusts every source address and a
    spoofed X-Forwarded-Uri skips the sign-in. Pocket ID's TRUST_PROXY=true trusts 0.0.0.0/0
    (env_config.go TrustProxyConfig.UnmarshalText): each trusts its own Caddy's fixed address."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    caddy_address = re.search(r"ipv4_address: (\S+)", _service(compose, "tailscale")).group(1)
    caddy_auth_address = re.search(r"ipv4_address: (\S+)", _service(compose, "tailscale-auth")).group(1)
    # XERSCOPE_RELAY_ADDRESS: the relay's, on two machines only (ADR-0048, tests/test_two_machines.py)
    assert _flags("oauth2-proxy")["trusted-proxy-ip"] == f"${{XERSCOPE_RELAY_ADDRESS:-{caddy_address}}}/32"
    assert re.search(rf"TRUST_PROXY: {re.escape(caddy_auth_address)}/32\s", _service(compose, "pocket-id"))
    import ipaddress

    subnets = dict(
        re.findall(
            r"^  (\w+):[^\n]*\n(?:\s+#.*\n|\s+internal: true.*\n|\s+ipam:\n|\s+config:\n)*\s+- subnet: (\S+)",
            compose,
            re.M,
        )
    )
    assert ipaddress.ip_address(caddy_address) in ipaddress.ip_network(subnets["internal"])
    assert ipaddress.ip_address(caddy_auth_address) in ipaddress.ip_network(subnets["identity"])
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()  # Caddy never forwards the client's X-Forwarded-Uri,
    assert re.search(r"^\s+header_up X-Forwarded-Uri /$", caddy, re.M)  # nor the address asked, which oauth2-proxy logs


@pytest.mark.oracle("property")
def test_the_public_identity_node_shares_no_network_with_the_app():
    """The app trusts the identity headers Caddy copies (app/access/sign_in.py): only Caddy (tailscale's
    namespace) and oauth2-proxy may reach it. Pocket ID and caddy-auth face the internet through their
    own node; on another network, neither can call app:8501 with forged headers (ASVS 9.1.1, 6.8.2)."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()

    def networks(service: str) -> set[str] | str:
        """The networks of ``service``, listed inline or as a block; its network_mode when it has one."""
        block = _service(compose, service)
        if mode := re.search(r"^    network_mode: (\S+)", block, re.M):
            return mode[1]
        inline = re.search(r"^    networks: \[([^\]]*)\]", block, re.M)
        if inline:
            return {name.strip() for name in inline[1].split(",")}
        listed = re.search(r"^    networks:[^\n]*\n((?:      [^\n]*\n|\s*#[^\n]*\n)+)", block, re.M)
        return set(re.findall(r"^      ([\w-]+):", listed[1], re.M))

    expected = {
        "xerscope": {"internal"},
        "tailscale": {"egress", "internal"},
        "caddy": "service:tailscale",
        "oauth2-proxy": {"internal", "identity", "sessions"},  # it alone reaches Pocket ID and the store
        "sessions": {"sessions"},
        "pocket-id": {"identity"},
        "issuer-keys": {"identity"},
        "tailscale-auth": {"egress", "identity"},
        "caddy-auth": "service:tailscale-auth",
        "lexicon-init": "none",
    }
    services = compose.split("\nservices:\n", 1)[1].split("\nvolumes:\n", 1)[0]
    assert set(re.findall(r"^  ([\w-]+):", services, re.M)) == set(expected)  # a new service is placed here
    assert {service: networks(service) for service in expected} == expected
    assert re.search(r"^  identity:[^\n]*\n\s+internal: true", compose, re.M)  # no gateway either


@pytest.mark.oracle("standard")
def test_pocket_id_takes_passkeys_only_and_its_settings_from_the_file():
    """ASVS 6.3.3 (user verification: the passkey and a PIN or biometric), 6.3.6 (email never a factor),
    sign-ups off (the admin creates each account). UI_CONFIG_DISABLED makes these values the ones in
    force (appconfig/service.go), so this test reads what runs."""
    pocket_id = _service((ROOT / "deploy" / "compose.yaml").read_text(), "pocket-id")
    env = dict(re.findall(r"^\s+([A-Z_]+): \"?([^\"\s#]+)", pocket_id, re.M))
    expected = {
        "UI_CONFIG_DISABLED": "true",
        "WEBAUTHN_USER_VERIFICATION": "required",
        "ALLOW_USER_SIGNUPS": "disabled",
        "EMAIL_ONE_TIME_ACCESS_AS_UNAUTHENTICATED_ENABLED": "false",
        "EMAIL_ONE_TIME_ACCESS_AS_ADMIN_ENABLED": "false",
        "ALLOW_INSECURE_CALLBACK_URLS": "false",
        "ANALYTICS_DISABLED": "true",
        "VERSION_CHECK_DISABLED": "true",
        "ICON_LIBRARY_URL": "disabled",  # its default loads client logos from cdn.jsdelivr.net in the admin's browser
        "ENCRYPTION_KEY_FILE": "/run/secrets/idp_encryption_key",
        "TLS_CERT_FILE": "/pki/idp.crt",
        "TLS_KEY_FILE": "/pki/idp.key",
        "EMAILS_VERIFIED": "true",  # oauth2-proxy refuses an ID token with email_verified=false (provider_data.go)
        "LOG_LEVEL": "warn",  # no request lines: their query holds state and nonce
        "ALLOW_OWN_ACCOUNT_EDIT": "false",  # a reader cannot take another's email, the key of the readers file
        "REQUIRE_USER_EMAIL": "true",
        "SESSION_DURATION": "15",
        "AUDIT_LOG_RETENTION_DAYS": "90",  # ADR-0031, "Logs"
        "APP_URL": "https://${XERSCOPE_AUTH_HOST}",
        "TRUST_PROXY": "172.30.32.11/32",
    }
    assert env == expected  # nothing else: DISABLE_RATE_LIMITING or a second TRUSTED_PLATFORM would weaken it
    assert not any(name.startswith("SMTP_") or name == "STATIC_API_KEY" for name in env)  # no mail, no master key
    df = (ROOT / "deploy" / "pocket-id" / "Dockerfile").read_text()
    assert "FROM ghcr.io/pocket-id/pocket-id:v2.19.3-distroless@sha256:" in df  # fixes GHSA-vrfp-679c-xc3x (<= v2.19.2)


@pytest.mark.oracle("standard")
def test_caddy_auth_lets_through_only_what_the_sign_in_uses():
    """The device flow cannot be turned off in Pocket ID v2.19.3 (oidc/client.go grants it to every
    client) and carried GHSA-vrfp-679c-xc3x: 404 on it, on PAR, on introspection and on the email code.
    Nor the token endpoint: oauth2-proxy exchanges its codes at the internal name.
    ASVS 10.4.6: no authorization request without code_challenge_method S256 and a code_challenge;
    fosite reads both with Form.Get (handler/pkce/handler.go), the first value of the decoded query,
    as Caddy's {http.request.uri.query.*} placeholders do."""
    auth = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    route = auth[auth.index("    route {") :]
    order = [
        route.index(word)
        for word in (
            "rate_limit {",
            "respond @no_pass 404",
            "respond @unused 404",
            "respond @sign_in_encoded 404",
            "respond @code_not_long 404",
            "respond @authorize_other 405",
            "respond @pkce_refused 400",
            "reverse_proxy https://idp:1411",
        )
    ]
    assert order == sorted(order)
    unused = re.search(r"@unused path (.+)", auth).group(1).split()
    assert {"/api/oidc/device/*", "/device", "/device/*", "/api/oidc/par", "/api/oidc/introspect"} <= set(unused)
    assert {"/api/oidc/token", "/api/device-login/*"} <= set(unused)
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert "--redeem-url=https://idp:1411/api/oidc/token" in compose  # or the line above ends every sign-in
    assert "not method GET" in auth
    assert (
        '{http.request.uri.query.interaction} != "" || ({http.request.uri.query.code_challenge_method} == "S256" '
        '&& {http.request.uri.query.code_challenge} != "")'
    ) in auth  # a resumed sign-in carries only `interaction`: Pocket ID restores the stored, filtered request
    assert "admin off" in auth and "default_bind 127.0.0.1" in auth
    assert "frame-ancestors 'none'" in auth and "Strict-Transport-Security" in auth
    # a first visit loads ~135 files of Pocket ID's pages at once: a lower limit answers 429 to its JS chunks
    assert re.search(r"^\s+events 300\b", auth, re.M) and "window 1m" in auth


def _provider_go(*left_out: str) -> str:
    """The lines deploy/pocket-id/Dockerfile changes, as Pocket ID v2.19.3 writes them in provider.go."""
    lines = [
        "\t\tEnforcePKCEForPublicClients:             true,",
        "\t\tEnablePKCEPlainChallengeMethod:          true,",
        "\t\tcompose.OAuth2AuthorizeExplicitFactory,",
        "\t\tcompose.OAuth2RefreshTokenGrantFactory,",
        "\t\tcompose.OpenIDConnectRefreshFactory,",
    ]
    return "".join(f"{line}\n" for line in lines if not any(word in line for word in left_out))


@pytest.mark.skipif(sys.platform != "linux", reason="the build's script runs with Linux's sh and sed")
@pytest.mark.oracle("standard")
def test_pocket_id_is_built_to_refuse_plain_pkce_and_refresh_tokens(tmp_path):
    """ASVS 10.4.6 and 10.4.8: the image's patch of provider.go, run as the Dockerfile writes it, before the
    compilation; the build stops when a line to change is missing or another refresh handler appears.
    The server so built is asked by scripts/idp_refusals.py (the CI job deploy)."""
    df = (ROOT / "deploy" / "pocket-id" / "Dockerfile").read_text()
    patch = re.search(r"^RUN (set -e; f=internal/oidc/provider\.go.*?)\n(?=RUN )", df, re.M | re.S)
    assert patch.start() < df.index("go build")
    source = tmp_path / "internal" / "oidc" / "provider.go"
    source.parent.mkdir(parents=True)

    def build(text: str) -> int:
        source.write_text(text, encoding="utf-8")
        script = patch.group(1).replace("\\\n", "")
        return subprocess.run(["sh", "-c", script], cwd=tmp_path, capture_output=True, check=False).returncode

    assert build(_provider_go()) == 0
    patched = source.read_text(encoding="utf-8")
    assert "EnforcePKCEForPublicClients:             true, EnforcePKCE: true,\n" in patched
    assert "EnablePKCEPlainChallengeMethod:          false,\n" in patched
    assert "Refresh" not in patched and "OAuth2AuthorizeExplicitFactory" in patched
    for gone in ("PKCEForPublic", "PKCEPlain", "RefreshTokenGrant", "ConnectRefresh"):
        assert build(_provider_go(gone)) != 0, gone
    assert build(_provider_go() + "\t\tcompose.OtherRefreshFactory,\n") != 0
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert "python3 ../scripts/idp_refusals.py --ca pki/ca.crt" in workflow


@pytest.mark.skipif(sys.platform != "linux", reason="the build's script runs with Linux's sh and sed")
@pytest.mark.oracle("standard")
def test_pocket_id_is_built_to_make_every_login_code_twelve_characters_long(tmp_path):
    """ASVS 6.3.1: the length of a code holds where the limit per address does not (ADR-0048). The image's patch of
    service.go, run as the Dockerfile writes it, before the compilation; the build stops unless the line to change is
    there exactly once."""
    df = (ROOT / "deploy" / "pocket-id" / "Dockerfile").read_text()
    patch = re.search(r"^RUN (set -e; f=internal/onetimeaccess/service\.go.*?)\n(?=RUN )", df, re.M | re.S)
    assert patch.start() < df.index("go build")
    source = tmp_path / "internal" / "onetimeaccess" / "service.go"
    source.parent.mkdir(parents=True)

    def build(*lines: str) -> int:
        source.write_text("".join(f"\t{line}\n" for line in lines), encoding="utf-8")
        script = patch.group(1).replace("\\\n", "")
        return subprocess.run(["sh", "-c", script], cwd=tmp_path, capture_output=True, check=False).returncode

    # the three lengths as v2.19.3 writes them
    short, long, device = (
        f"{name:<36}= {n}" for name, n in (("shortTokenLength", 6), ("longTokenLength", 12), ("deviceTokenLength", 16))
    )
    assert build(short, long, device) == 0
    assert re.findall(r"(\w+)TokenLength\s+= (\d+)", source.read_text(encoding="utf-8")) == [
        ("short", "12"),
        ("long", "12"),
        ("device", "16"),
    ]
    assert build(long, device) != 0 and build(short, short, long) != 0
    assert build(short.replace("6", "8"), long, device) != 0


def test_caddy_auth_refuses_a_one_time_code_shorter_than_twelve():
    """The release of Pocket ID v2.19.3 makes a 6-character code for a TTL of 15 minutes or less
    (onetimeaccess/service.go): about 3e10 guesses (56^6), and its own limit is per address (6 a minute). Every code
    of our build has 12, so caddy-auth refuses any other at both paths that take one; the admin's call that creates a
    code (/api/users/<id>/one-time-access-token) is not one of them."""
    auth = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    block = re.search(r"@code_not_long \{(.*?)\n        \}", auth, re.S).group(1)
    assert re.search(r"^\s+path /lc/\* /api/one-time-access-token/\*$", block, re.M)
    pattern = re.search(r"not path_regexp (\S+)", block).group(1)
    assert "X-Refused-By code-length" in auth
    for path, refused in (
        ("/lc/r5j0x7", True),
        ("/api/one-time-access-token/r5j0x7", True),
        ("/lc/t6hWnR3BgB7k", False),
        ("/api/one-time-access-token/t6hWnR3BgB7k", False),
        ("/lc/t6hWnR3BgB7kX", True),
        ("/lc/t6hWnR3BgB7k/x", True),
        ("/lc/", True),
    ):
        assert (re.search(pattern, path) is None) is refused, path
    assert not re.fullmatch(r"/lc/.*|/api/one-time-access-token/.*", "/api/users/u1/one-time-access-token")
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert re.search(r'^\s+REQUIRE_USER_EMAIL: "true"', _service(compose, "pocket-id"), re.M)


@pytest.mark.oracle("property")
def test_pocket_id_answers_only_through_its_secret_entry_or_its_pass():
    """Pocket ID cannot sit under a prefix (APP_URL takes no path, its pages call /api from the root):
    caddy-auth answers 404 unless the request comes through /<XERSCOPE_AUTH_PATH>/..., which sets the
    pass cookie (__Host-: Secure, Path=/, no Domain) and goes on without the prefix, or carries that
    cookie. oauth2-proxy sends readers through the entry; the entry is masked in both Caddys' logs."""
    auth = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    route = auth[auth.index("    route {") :]
    entry = [
        route.index(word)
        for word in (
            "@entry path /{$XERSCOPE_AUTH_PATH}/*",
            "vars @entry entered yes",
            "header @entry +Set-Cookie",
            "uri @entry strip_prefix /{$XERSCOPE_AUTH_PATH}",
            "redir @entered {uri} 302",
            "respond @no_pass 404",
        )
    ]
    assert entry == sorted(entry)  # the cookie and the redirect before the check, the check before all else
    # a redirect, not a rewrite: Pocket ID's pages route on the browser's address, which must lose the prefix
    assert "@entered vars entered yes" in auth
    cookie = re.search(r'header @entry \+Set-Cookie "([^"]+)"', auth).group(1)
    assert cookie.startswith("__Host-xerscope-pass={$XERSCOPE_AUTH_PATH};")
    assert {"Path=/", "Secure", "HttpOnly", "SameSite=Lax"} <= {part.strip() for part in cookie.split(";")}
    assert "Domain" not in cookie
    assert '@no_pass not header_regexp Cookie "(^|; *)__Host-xerscope-pass={$XERSCOPE_AUTH_PATH}(;|$)"' in auth
    # the regexp accepts the pass among other cookies and refuses another value or a longer name
    pattern = re.compile(r"(^|; *)__Host-xerscope-pass=abc(;|$)")
    assert pattern.search("a=1; __Host-xerscope-pass=abc") and pattern.search("__Host-xerscope-pass=abc; b=2")
    assert not pattern.search("__Host-xerscope-pass=abcd") and not pattern.search("x__Host-xerscope-pass=abc")
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    # oauth2-proxy sends the reader's browser through the entry
    oauth2 = _service(compose, "oauth2-proxy")
    assert "- --login-url=https://${XERSCOPE_AUTH_HOST}/${XERSCOPE_AUTH_PATH:?" in oauth2
    assert re.search(r"--login-url=\S+\$\{XERSCOPE_AUTH_PATH:\?[^}]*\}/authorize\n", oauth2)
    for service in ("caddy", "caddy-auth"):  # required: an empty value would make the log's regexp match everywhere
        assert "XERSCOPE_AUTH_PATH: ${XERSCOPE_AUTH_PATH:?" in _service(compose, service), service
    assert auth.count("regexp {$XERSCOPE_AUTH_PATH} <auth-path>") == 3  # error log, access log, Location
    assert "regexp {$XERSCOPE_AUTH_PATH} <auth-path>" in (ROOT / "deploy" / "Caddyfile").read_text()
    assert "XERSCOPE_AUTH_PATH=<random-2>" in (ROOT / "deploy" / ".env.example").read_text()


@pytest.mark.oracle("property")
def test_no_response_names_its_server_errors_included():
    """The first deployment's log showed "Server: Caddy" on each 429 and "Via: 2.0 Caddy" on every proxied response:
    a deferred `header -Server` skips an error, and reverse_proxy adds Via. Both Caddyfiles delete both,
    at the site level and in the error route; the deploy job reads the 404, the 302 and the 429."""
    for name in ("Caddyfile", "Caddyfile.auth"):
        text = (ROOT / "deploy" / name).read_text()
        assert re.search(r"^    header -Via\b", text, re.M) and re.search(r"^    header -Server\b", text, re.M), name
        errors = text[text.index("    handle_errors {") : text.index("    }", text.index("    handle_errors {"))]
        assert "header -Server" in errors and "header -Via" in errors and "respond {err.status_code}" in errors, name
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert "the 429 names its server" in wf and "a response names its server" in wf


@pytest.mark.oracle("standard")
def test_every_hop_inside_the_stack_is_tls_trusting_the_internal_ca_only():
    """ASVS 12.3.3 (TLS between internal HTTP services) and 12.3.4 (a consuming service trusts only the
    specific internal CA): Caddy -> oauth2-proxy and app, caddy-auth and oauth2-proxy -> Pocket ID."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    auth = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    for text, hops in ((caddy, 3), (auth, 1)):
        dialled = re.findall(r"(?:reverse_proxy|forward_auth)(?:\s+@\w+)?\s+(\S+)\s*\{", text)
        assert len(dialled) == hops and all(url.startswith("https://") for url in dialled), dialled
        assert text.count("tls_trust_pool file /pki/ca.crt") == hops
        assert "tls_insecure_skip_verify" not in text
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert "STREAMLIT_SERVER_SSL_CERT_FILE: /pki/app.crt" in _service(compose, "xerscope")
    assert (
        _flags("oauth2-proxy")["tls-cert-file"] == "/pki/oauth2.crt"
        and _flags("oauth2-proxy")["https-address"] == ":4443"
    )
    assert _flags("oauth2-proxy")["http-address"].startswith("127.0.0.1:")  # its plain listener: its own loopback
    assert "/pki/idp.crt" in _service(compose, "pocket-id")
    # each service mounts its own key and nobody else's
    for service, own in (
        ("xerscope", "app"),
        ("oauth2-proxy", "oauth2"),
        ("sessions", "sessions"),
        ("pocket-id", "idp"),
        ("caddy", None),  # the public certificate's key is Caddy's own, in caddy-data/
        ("caddy-auth", None),
        ("tailscale", None),
        ("tailscale-auth", None),
    ):
        keys = re.findall(r"\./pki/([\w-]+)\.key", _service(compose, service))
        assert keys == ([own] if own else []), (service, keys)
    script = (ROOT / "deploy" / "pki.sh").read_text()
    assert "issue app" in script and "issue oauth2" in script and "issue idp" in script
    assert "rm -f ca.key" in script  # the CA signs once and is gone: a stolen pki/ issues nothing
    # never `req -x509 -addext`: some openssl.cnf already add basicConstraints, and the CA then holds
    # it twice, which Caddy and oauth2-proxy (Go) refuse at start
    commands = [line for line in script.splitlines() if line.lstrip().startswith("openssl")]
    assert not any("-addext" in line for line in commands) and "-extfile ca.ext" in script
    assert "issue sessions" in script and "chmod 600 app.key oauth2.key idp.key sessions.key\n" in script


@pytest.mark.oracle("property")
def test_ci_runs_the_scripts_that_need_root_as_root():
    """pki.sh and sessions.sh give files to the containers' accounts: their two tests need root, which the suite
    does not have on the runners, so one step runs them with it and fails rather than skips (docs/adr/0008)."""
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    step = wf[wf.index("- name: Deploy scripts, run as root") : wf.index("- name: CLI smoke test")]
    assert "if: matrix.os == 'ubuntu-latest' && matrix.python == '3.14'\n" in step
    assert "sudo env XERSCOPE_REQUIRE=root " in step
    for name in (
        "test_the_pki_script_issues_four_certificates_its_ca_alone_verifies",
        "test_the_sessions_script_writes_a_password_and_its_hash",
    ):
        assert f"tests/test_docker.py::{name}" in step, name


@pytest.mark.oracle("property")
def test_the_pki_script_issues_four_certificates_its_ca_alone_verifies(tmp_path):
    """Runs pki.sh: each certificate verifies against ca.crt, names its service, and each key is 600."""
    import os
    import shutil
    import stat
    import subprocess

    if not shutil.which("openssl") or not hasattr(os, "geteuid") or os.geteuid() != 0:
        missing("root", "pki.sh needs openssl and root (it gives each key to its container's account)")
    shutil.copy(ROOT / "deploy" / "pki.sh", tmp_path / "pki.sh")
    subprocess.run(["sh", "pki.sh", "1028"], cwd=tmp_path, check=True, capture_output=True)
    pki = tmp_path / "pki"
    assert sorted(path.name for path in pki.iterdir()) == [
        "app.crt",
        "app.key",
        "ca.crt",
        "idp.crt",
        "idp.key",
        "oauth2.crt",
        "oauth2.key",
        "sessions.crt",
        "sessions.key",
    ]
    for name, owner in (("app", 1028), ("oauth2", 65532), ("idp", 65532), ("sessions", 65532)):
        verify = subprocess.run(
            ["openssl", "verify", "-CAfile", str(pki / "ca.crt"), str(pki / f"{name}.crt")],
            capture_output=True,
            text=True,
            check=False,
        )
        assert verify.returncode == 0 and verify.stdout.strip().endswith(": OK"), verify.stdout + verify.stderr
        names = subprocess.run(
            ["openssl", "x509", "-in", str(pki / f"{name}.crt"), "-noout", "-ext", "subjectAltName"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert f"DNS:{name}," in names and "DNS:localhost" in names
        key = (pki / f"{name}.key").stat()
        assert stat.S_IMODE(key.st_mode) == 0o600 and key.st_uid == owner
    # Go refuses a certificate holding an extension twice
    for name in ("ca", "app", "oauth2", "idp", "sessions"):
        text = subprocess.run(
            ["openssl", "x509", "-in", str(pki / f"{name}.crt"), "-noout", "-text"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        extensions = re.findall(r"^\s+X509v3 ([A-Za-z ]+?):", text, re.M)
        assert extensions and len(extensions) == len(set(extensions)), (name, extensions)
    assert stat.S_IMODE(pki.stat().st_mode) == 0o755


@pytest.mark.oracle("standard")
def test_the_logs_keep_no_oauth_code_or_state():
    """ASVS 16.2.5: a callback's one-time code and state, and the authorize request's challenge and
    nonce, are masked in both Caddys' logs; Caddy masks Cookie and Authorization by itself."""
    caddy = (ROOT / "deploy" / "Caddyfile").read_text()
    auth = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    assert caddy.count("regexp ([?&](code|state)=)[^&]* ${1}REDACTED") == 3  # error log (uri, X-Forwarded-Uri), access
    assert caddy.count("regexp ([?&](code|state|code_challenge|nonce)=)[^&]* ${1}REDACTED") == 1  # Location
    # error log, access log, Location
    assert auth.count("([?&](code|state|code_challenge|nonce|id_token_hint)=)[^&]* ${1}REDACTED") == 3
    import re as regex

    sample = "/abc/oauth2/callback?code=SECRET1&state=SECRET2&x=1"
    masked = regex.sub(r"([?&](code|state)=)[^&]*", r"\g<1>REDACTED", sample)
    assert masked == "/abc/oauth2/callback?code=REDACTED&state=REDACTED&x=1"


def _masked_by(caddyfile: str, field: str, text: str) -> str:
    """`text` after the regexp operations the site's access log applies to `field`, in the file's
    order (Caddy v2.11.9 modules/logging/filters.go, MultiRegexpFilter.processString). The two
    environment values are "appprefix" and "authentry"; Go's ${1} is Python's \\g<1>."""
    site_log = caddyfile[caddyfile.rindex("    log {") :]
    block = site_log[site_log.index(f"{field} multi_regexp {{") :]
    block = block[: block.index("\n            }")]
    block = block.replace("{$XERSCOPE_PATH}", "appprefix").replace("{$XERSCOPE_AUTH_PATH}", "authentry")
    for pattern, replacement in re.findall(r"^\s+regexp (\S+) (\S+)", block, re.M):
        text = re.sub(pattern, replacement.replace("${1}", r"\g<1>"), text)
    return text


@pytest.mark.oracle("standard")
def test_the_identity_node_logs_no_secret_a_reader_or_the_admin_sends():
    """ASVS 16.2.5. The first deployment's log of 2026-12-02 held, in clear: the admin's API key (X-Api-Key, the curl
    of docs/deploy.md §3), a reader's one-time code (/lc/<code>, POST /api/one-time-access-token/<code>),
    the app's prefix (redirect_uri, Pocket ID's redirect to the callback, a prefix typed on this host),
    and the challenge and nonce the entry's redirect repeats. Each sample has the shape of a line of that
    log; the expected text is the sample with each secret replaced by hand."""
    auth = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    assert auth.count("request>headers>X-Api-Key delete") == 1  # error log
    assert "request>headers delete" in auth[auth.rindex("    log {") :]  # access log: no request header at all
    assert auth.count("regexp {$XERSCOPE_PATH} <prefix>") == 3  # error log, access log, Location
    assert "XERSCOPE_PATH: ${XERSCOPE_PATH:?" in _service((ROOT / "deploy" / "compose.yaml").read_text(), "caddy-auth")
    requests = {
        "/authentry/lc/a1b2c3": "/<auth-path>/lc/REDACTED",
        "/lc/a1b2c3?redirect=/settings": "/lc/REDACTED?redirect=/settings",
        "/api/one-time-access-token/a1b2c3d4e5f6": "/api/one-time-access-token/REDACTED",
        "/api/users/7/one-time-access-token": "/api/users/7/one-time-access-token",  # the admin's call: no code
        "/appprefix": "/<prefix>",
        "/authorize?client_id=x&nonce=n&redirect_uri=https%3A%2F%2Fa.ts.net%2Fappprefix%2Foauth2%2Fcallback&state=s": (
            "/authorize?client_id=x&nonce=REDACTED"
            "&redirect_uri=https%3A%2F%2Fa.ts.net%2F<prefix>%2Foauth2%2Fcallback&state=REDACTED"
        ),
    }
    for request, expected in requests.items():
        assert _masked_by(auth, "request>uri", request) == expected
    locations = {
        "/lc/a1b2c3": "/lc/REDACTED",
        "/authorize?client_id=x&code_challenge=c&code_challenge_method=S256&nonce=n&state=s": (
            "/authorize?client_id=x&code_challenge=REDACTED&code_challenge_method=S256&nonce=REDACTED&state=REDACTED"
        ),
        "https://app.ts.net/appprefix/oauth2/callback?code=c&iss=i&state=s": (
            "https://app.ts.net/<prefix>/oauth2/callback?code=REDACTED&iss=i&state=REDACTED"
        ),
        "/interaction?interaction=4c405e21": "/interaction?interaction=4c405e21",  # kept: it ties a sign-in's lines
    }
    for location, expected in locations.items():
        assert _masked_by(auth, "resp_headers>Location", location) == expected
    # the app's node: its redirect to Pocket ID carries the challenge and the nonce too
    start = "https://auth.ts.net/authentry/authorize?code_challenge=c&nonce=n&redirect_uri=https%3A%2F%2Fa%2Fappprefix%2Fcb&state=s"
    assert _masked_by((ROOT / "deploy" / "Caddyfile").read_text(), "resp_headers>Location", start) == (
        "https://auth.ts.net/<auth-path>/authorize?code_challenge=REDACTED&nonce=REDACTED"
        "&redirect_uri=https%3A%2F%2Fa%2F<prefix>%2Fcb&state=REDACTED"
    )
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()  # the deploy job sends each through the real Caddy
    for sent in ('-H "X-Api-Key: ci0secret0key"', "lc/ci0secret0lc", "api/one-time-access-token/ci0secret0token"):
        assert sent in wf, sent


PINNED_ACTION = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\S+")
LOCAL_WORKFLOW = re.compile(r"\./\.github/workflows/[\w.-]+\.yml")


@pytest.mark.oracle("property")
def test_every_workflow_action_is_pinned_by_commit_sha():
    """SECURITY.md ("GitHub Actions are pinned by commit SHA"), docs/adr/0026: every ``uses:`` of every
    workflow names a 40-hex commit followed by its release in a comment, or a workflow of this repository.
    A tag (``@v4``) can be moved to other code after the review; a commit cannot."""
    references = []
    for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        found = re.findall(r"^\s*(?:- )?uses:\s*(.+?)\s*$", workflow.read_text(encoding="utf-8"), re.M)
        references += [(workflow.name, reference) for reference in found]
    assert references, "no `uses:` found under .github/workflows"
    unpinned = [
        (workflow_name, reference)
        for workflow_name, reference in references
        if not PINNED_ACTION.fullmatch(reference) and not LOCAL_WORKFLOW.fullmatch(reference)
    ]
    assert not unpinned, f"pin by commit SHA with the release in a comment (owner/repo@<40 hex> # vX.Y.Z): {unpinned}"


def _inside_the_prefix() -> str:
    """The Caddyfile's directives for the app's prefix, in the order Caddy runs them (``route``), comments out."""
    caddy = re.sub(r"(?m)(^|\s)#.*$", "", (ROOT / "deploy" / "Caddyfile").read_text())
    return caddy[caddy.index("handle /{$XERSCOPE_PATH}/*") :]


@pytest.mark.oracle("standard")
def test_the_sign_in_redirect_escapes_the_path_asked():
    """ASVS 5.0.0 1.2.2: a "&" or "#" typed in the path stays in ``rd`` and adds no parameter. The path is read
    before the prefix is stripped, or the reader would come back outside the app."""
    inside = _inside_the_prefix()
    asked = re.search(r"redir @plain \S+oauth2/start\?rd=(\S+) 302", inside)
    assert asked.group(1) == "{http.request.uri.path_escaped}"
    # any other address leads to the app's root: oauth2-proxy would log some of them with the prefix
    assert re.search(r"redir \* \S+oauth2/start\?rd=/\{\$XERSCOPE_PATH\}/ 302", inside)
    plain = re.compile(re.search(r"@plain vars_regexp \{http\.request\.uri\.path\} (\S+)", inside).group(1))
    for path in ("/abc/", "/abc/Overview", "/abc/x&rd=y#z", "/abc/static/js/index.C1_x-2.js"):
        assert plain.search(path), path
    for path in ("/abc//x", "/abc/./x", "/abc/../x", "/abc/ /x", "/abc/\\x", "/abc/x\\..\\y", "//abc/x"):
        assert not plain.search(path), path
    assert inside.index("forward_auth https://oauth2:4443") < inside.index("uri strip_prefix /{$XERSCOPE_PATH}")


@pytest.mark.oracle("standard")
def test_only_the_app_s_own_page_signs_out_and_it_clears_the_browser():
    """ASVS 5.0.0 3.5.3: another site's link does not sign a reader out. 14.3.1: the sign-out clears cookies,
    storage and cache. The refusal comes first: the header reaches every answer written after its line."""
    inside = _inside_the_prefix()
    refused = re.search(r"@sign_out_from_elsewhere \{(.*?)\}\s*respond @sign_out_from_elsewhere 403", inside, re.S)
    assert re.findall(r"header Sec-Fetch-Site (\S+)", refused.group(1)) == ["cross-site", "same-site"]
    cleared = inside.index('header @sign_out >Clear-Site-Data `"cache", "cookies", "storage"`')
    assert refused.end() < cleared < inside.index("reverse_proxy @oauth2")


@pytest.mark.oracle("standard")
def test_a_websocket_opens_from_the_app_s_own_page_only():
    """ASVS 5.0.0 4.4.2: the Origin of the handshake is the application's, exactly; asked after the sign-in."""
    inside = _inside_the_prefix()
    rule = re.search(
        r"@websocket_from_elsewhere \{\s*header Upgrade \*\s*not header Origin (\S+)\s*\}"
        r"\s*respond @websocket_from_elsewhere 403",
        inside,
    )
    assert rule.group(1) == "https://{$XERSCOPE_HOST}"
    assert inside.index("forward_auth ") < rule.start() < inside.index("reverse_proxy https://app:8501")


@pytest.mark.oracle("standard")
def test_uploads_are_bounded_at_the_edge_and_pocket_id_takes_no_picture():
    """ASVS 5.0.0 5.2.1: size and number of uploads. The app takes 1 MB; an image is of no use to it."""
    inside = _inside_the_prefix()
    assert re.search(r"request_body @upload \{\s*max_size 2MB\s*\}", inside)
    zone = re.search(r"zone uploads \{.*?events 30\s+window 10m", inside, re.S).group()
    assert "method PUT" in zone and "/_stcore/upload_file/*" in zone and "key {client_ip}" in zone
    identity = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    images = re.search(r"@image_upload \{(.*?)\}\s*respond @image_upload 404", identity, re.S)
    assert "not method GET HEAD" in images.group(1)
    for path in ("/api/users/*/profile-picture", "/api/application-images/*", "/api/oidc/clients/*/logo"):
        assert path in images.group(1)
    assert images.end() < identity.index("reverse_proxy https://idp:1411")


@pytest.mark.oracle("property")
def test_pillow_is_neither_installed_nor_needed_by_a_page():
    """Pillow 13.0.0 has a vulnerability without a fix (CVE-2026-137940): the lockfile holds a later release or none.
    Streamlit imports it only to show a picture, so while it is left out (pyproject.toml, [tool.uv]) no page
    shows one."""
    import tomllib

    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    locked = [package["version"] for package in packages if package["name"] == "pillow"]
    if locked:
        assert all(tuple(int(part) for part in version.split(".")[:3]) > (13, 0, 0) for version in locked), locked
        return
    pictures = re.compile(r"\bst\.(image|logo|camera_input|pyplot)\(|\bPIL\b")
    app = (ROOT / "src" / "xerscope").rglob("*.py")
    assert not [path.name for path in app if pictures.search(path.read_text(encoding="utf-8"))]


@pytest.mark.oracle("standard")
def test_the_app_checks_every_reader_against_the_file_oauth2_proxy_reads():
    """ASVS 5.0.0 7.3.1, 7.3.2, 7.4.2, 8.2.1: without XERSCOPE_SIGN_IN=required the app checks nobody, and
    with another file than oauth2-proxy's a removed reader keeps an open page."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8")
    app, proxy = _service(compose, "xerscope"), _service(compose, "oauth2-proxy")
    settings = re.findall(r"^\s+(XERSCOPE_SIGN_IN|XERSCOPE_READERS): (\S+)", app, re.M)
    assert sorted(settings) == [("XERSCOPE_READERS", "/readers/emails.txt"), ("XERSCOPE_SIGN_IN", "required")]
    assert _flags("oauth2-proxy")["authenticated-emails-file"] == "/readers/emails.txt"
    mounts = [re.findall(r"^\s+- (\S+:/readers\S*)", block, re.M) for block in (app, proxy)]
    assert mounts == [["./readers:/readers:ro"]] * 2


@pytest.mark.oracle("standard")
def test_the_identity_reaches_the_app_one_way_only():
    """ASVS 5.0.0 4.1.3: oauth2-proxy names the reader, Caddy copies those two headers and nothing sets
    them otherwise; a variable of oauth2-proxy could override a flag this file checks, so it has none."""
    flags = _flags("oauth2-proxy")
    assert flags["set-xauthrequest"] == flags["set-authorization-header"] == "true"
    assert flags["reverse-proxy"] == "true"
    proxy = _service((ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8"), "oauth2-proxy")
    assert not re.search(r"^\s+[\"']?(environment|env_file|<<)[\"']?:", proxy, re.M)
    caddy = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert re.findall(r"^\s+copy_headers (.*?)\s*(?:#.*)?$", caddy, re.M) == ["X-Auth-Request-Email Authorization"]
    assert not re.search(r"^\s+(header_up|request_header) \S*(X-Auth-Request|Authorization)", caddy, re.M | re.I)


@pytest.mark.oracle("standard")
def test_each_service_behind_caddy_gets_the_visitor_s_address_from_caddy_alone():
    """ASVS 5.0.0 15.3.4: Caddy appends its peer (tailscaled, 127.0.0.1) to X-Forwarded-For, and Pocket ID
    reads the list from the right: one address for everybody, so one visitor's failed passkeys throttled
    all of them. oauth2-proxy logs X-Real-IP and X-Request-Id: a visitor must not choose them."""
    auth = (ROOT / "deploy" / "Caddyfile.auth").read_text(encoding="utf-8")
    pocket_id = auth[auth.index("reverse_proxy https://idp:1411 {") :]
    assert re.search(r"^\s+header_up X-Forwarded-For \{client_ip\}$", pocket_id, re.M)
    assert len(re.findall(r"^\s+header_up \S*X-Forwarded-For", auth, re.M)) == 1
    assert "client_ip_headers" not in auth
    for name, first_proxy in (("Caddyfile", "reverse_proxy @oauth2"), ("Caddyfile.auth", "reverse_proxy https://idp")):
        text = (ROOT / "deploy" / name).read_text(encoding="utf-8")
        before = text[text.index("route {") : text.index(first_proxy)]  # route: run in the order written
        assert re.search(r"^\s+request_header X-Real-IP \{client_ip\}$", before, re.M), name
        assert re.search(r"^\s+request_header -X-Request-Id$", before, re.M), name


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("path", ["compose.yaml", "deploy/compose.yaml"])
def test_each_container_has_its_share_of_the_host(path):
    """ANSSI-FT-082 R10 (memory, swap included), R11 (CPU: a weight, a quota being refused by a kernel
    without CFS bandwidth control, ADR-0025), R13 (each tmpfs with a size and a mode)."""
    compose = (ROOT / path).read_text(encoding="utf-8")
    services = re.findall(r"^  ([\w-]+):", re.split(r"\nservices:|\n(?:networks|volumes|secrets):", compose)[1], re.M)
    assert services
    for name in services:
        block = _service(compose, name)
        memory = re.search(r"^    mem_limit: (\S+)", block, re.M)
        swap = re.search(r"^    memswap_limit: (\S+)", block, re.M)
        assert memory and swap and memory.group(1) == swap.group(1), name  # equal: no swap
        assert re.search(r"^    pids_limit: \d+", block, re.M), name
        assert re.search(r"^    cpu_shares: \d+", block, re.M), name
        for folder in re.findall(r"^      - (/[\w/]+:\S*(?:size|mode)=\S+)", block, re.M):
            assert "size=" in folder and "mode=" in folder, (name, folder)


CADDYFILES = (("Caddyfile", "XERSCOPE_HOST"), ("Caddyfile.auth", "XERSCOPE_AUTH_HOST"))


@pytest.mark.oracle("property")
def test_tailscaled_forwards_the_visitor_bytes_and_opens_none():
    """ASVS 5.0.0 12.2.1: no plain HTTP entry. The visitor's TLS ends in our Caddy (ADR-0046):
    `tailscale-serve.json` asks for a raw TCP forward behind a PROXY protocol v2 header, never `HTTPS`,
    `TerminateTLS` or a web handler, which would make tailscaled obtain and hold a certificate of the name. Port
    8080 is claimed too: in userspace mode a tailnet peer that dials a port Serve does not claim reaches
    127.0.0.1 (Tailscale v1.106.6, wgengine/netstack/netstack.go:1816) and would write its own PROXY header.
    Funnel opens 443 only."""
    serve = json.loads((ROOT / "deploy" / "tailscale-serve.json").read_text())
    forward = {"TCPForward": "127.0.0.1:8080", "ProxyProtocol": 2}
    assert serve == {"TCP": {"443": forward, "8080": forward}, "AllowFunnel": {"${TS_CERT_DOMAIN}:443": True}}
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    for node in ("tailscale", "tailscale-auth"):
        block = _service(compose, node)
        assert "./tailscale-serve.json:/config/serve.json:ro" in block, node
        assert "SSL_CERT" not in block and "./pki/" not in block and "caddy-data" not in block, node  # no key


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("name", "host"), CADDYFILES)
def test_each_caddy_gets_and_holds_the_certificate_of_its_public_name(name, host):
    """The issuer is written out: without one, Caddy asks tailscaled for the certificate of a `*.ts.net` name
    (Caddy v2.11.9, modules/caddyhttp/autohttps.go, isTailscaleDomain). tls-alpn-01 on 8080, where the public
    443 arrives. The second address keeps the site without a Host filter."""
    caddy = (ROOT / "deploy" / name).read_text()
    assert f"\nhttps://{{${host}}}:8080, https://:8080 {{\n" in caddy
    tls = re.search(r"^    tls \{\n(.*?)^    \}\n", caddy, re.M | re.S).group(1)
    lines = [line.split(" #")[0].strip() for line in tls.splitlines() if not line.strip().startswith("#")]
    assert lines == [
        "protocols tls1.3",
        "key_type p384",
        "issuer acme {",
        "dir {$XERSCOPE_ACME_DIRECTORY:https://acme-v02.api.letsencrypt.org/directory}",
        "disable_http_challenge",
        "alt_tlsalpn_port 8080",
        "}",
    ]
    assert not re.search(r"^\s*tls /", caddy, re.M) and "get_certificate" not in caddy and "on_demand" not in caddy
    assert "auto_https disable_redirects" in caddy and "default_bind 127.0.0.1" in caddy
    service = "caddy" if name == "Caddyfile" else "caddy-auth"
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    assert re.search(rf"^\s+{host}: \$\{{{host}:\?", _service(compose, service), re.M)
    assert "XERSCOPE_ACME_DIRECTORY" not in compose  # the public authority on a host: CI alone names another


@pytest.mark.oracle("standard")
def test_no_caddy_gives_a_tls_session_ticket():
    """ANSSI SDE-NT-35 v1.2 R20: 24 hours at most. The Caddyfile cannot bound a ticket, so both Caddys read theirs
    through our adapter, which turns them off; the image does not build if it fails to, and CI asks a real client."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    command = "command: [caddy, run, --config, /etc/caddy/Caddyfile, --adapter, caddyfile-no-tickets]"
    for service in ("caddy", "caddy-auth"):
        assert command in _service(compose, service), service
    folder = ROOT / "deploy" / "caddy"
    assert 'RegisterAdapter("caddyfile-no-tickets"' in (folder / "notickets" / "notickets.go").read_text()
    caddy_release = re.search(r"^FROM caddy:([\d.]+)@", (folder / "Dockerfile").read_text(), re.M).group(1)
    assert f"caddy/v2 v{caddy_release}\n" in (folder / "notickets" / "go.mod").read_text()
    assert 'grep -q \'"session_tickets":{"disabled":true}\'' in (folder / "Dockerfile").read_text()
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    for check in ('grep -q "New Session Ticket" tls13.txt', 'grep -q "alert protocol version" tls12.txt'):
        assert check in workflow, check


@pytest.mark.oracle("property")
@pytest.mark.parametrize("name", [name for name, _ in CADDYFILES])
def test_each_caddy_reads_the_visitor_address_from_a_required_proxy_header(name):
    """An `allow` line would make the header optional (Caddy v2.11.9,
    modules/caddyhttp/proxyprotocol/listenerwrapper.go, PolicyUSE): `fallback_policy require` alone refuses a
    connection without one. The wrapper comes before `tls`, and no header of the visitor's is trusted."""
    caddy = (ROOT / "deploy" / name).read_text()
    wrappers = re.search(r"listener_wrappers \{\n(.*?)\n        \}\n", caddy, re.S).group(1)
    assert [line.strip() for line in wrappers.splitlines()] == [
        "proxy_protocol {",
        "timeout 5s",
        "fallback_policy require",
        "}",
        "tls",
    ]
    directives = [line.strip() for line in caddy.splitlines() if not line.strip().startswith("#")]
    assert not any(line.startswith(("allow ", "trusted_proxies")) for line in directives)
    assert "protocols h1" in directives and "read_header 10s" in directives and "idle 1m" in directives


@pytest.mark.oracle("property")
def test_each_public_certificate_key_stays_on_the_disk_in_its_own_folder():
    """Let's Encrypt gives 5 certificates per exact name per 7 days (letsencrypt.org/docs/rate-limits): the key
    and the ACME account are kept across starts, one folder per node, mounted by its Caddy alone and never made
    by Docker (a root folder Caddy could not write)."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    for service, folder in (("caddy", "app"), ("caddy-auth", "auth")):
        block = _service(compose, service)
        mount = rf"- type: bind[^\n]*\n\s+source: \./caddy-data/{folder}[^\n]*\n\s+target: /data\n"
        assert re.search(mount + r"\s+bind:\n\s+create_host_path: false", block), service
        assert "- /data:" not in block, service
    assert compose.count("source: ./caddy-data/") == 2
    assert "deploy/caddy-data/" in (ROOT / ".gitignore").read_text().splitlines()
    pki = (ROOT / "deploy" / "pki.sh").read_text()
    assert re.findall(r"^issue (\S+)", pki, re.M) == ["app", "oauth2", "idp", "sessions"]


@pytest.mark.oracle("property")
def test_ci_puts_a_relay_that_opens_nothing_in_tailscale_place():
    """Both CI jobs run the stack of the host behind HAProxy in TCP mode, which writes the PROXY protocol v2
    header as `tailscale-serve.json` asks of tailscaled, with Pebble as the certificate authority: the
    certificate each Caddy serves is issued through the relay."""
    relay = (ROOT / "deploy" / "ci" / "haproxy.cfg").read_text()
    assert "mode tcp" in relay and "server caddy 127.0.0.1:8080 send-proxy-v2" in relay and " ssl" not in relay
    override = (ROOT / "deploy" / "ci" / "compose.edge.yaml").read_text()
    for image in re.findall(r"^\s+image: (\S+)", override, re.M):
        assert re.search(r"@sha256:[0-9a-f]{64}$", image), image
    assert "XERSCOPE_ACME_DIRECTORY: https://pebble:14000/dir" in override
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    for check in (
        '"msg":"served key authentication certificate"',
        "answers without a PROXY header",
        "no peer certificate available",
        "a forged address is believed",
        "grep -c order-plz",
        'grep -q " 400 "',  # plain HTTP gets nothing of the site
    ):
        assert check in wf, check
    assert "ci/compose.edge.yaml" in (ROOT / ".github" / "workflows" / "signed-in.yml").read_text()


@pytest.mark.oracle("standard")
def test_oauth2_proxy_answers_a_browser_on_the_pages_of_the_sign_in_alone():
    """OWASP ASVS 5.0.0 7.4.1. oauth2-proxy routes on the encoded path (v7.15.6 oauthproxy.go, UseEncodedPath)
    and gives the ID token on any path of its catch-all; Caddy's "path" matcher decodes and cleans. The pages
    passed on are matched on the address as sent, and no answer of them keeps a header naming the reader."""
    inside = _inside_the_prefix()
    pattern = re.search(r"@oauth2 vars_regexp \{http\.request\.orig_uri\} (\S+)", inside).group(1)
    assert f"not vars_regexp {{http.request.orig_uri}} {pattern}\n" in inside  # one list, its complement closed
    assert re.search(r"@oauth2_closed \{\s*path /\{\$XERSCOPE_PATH\}/oauth2/\*\s", inside)
    passed = re.compile(pattern.replace("{$XERSCOPE_PATH}", "p"))
    static = ("static/css/all.min.css", "static/css/bulma.min.css", "static/webfonts/fa-solid-900.woff2")
    for page in ("start?rd=%2Fp%2F", "callback?code=c&state=s", "sign_in", "sign_out?rd=/p/", *static):
        assert passed.search(f"/p/oauth2/{page}"), page
    for page in (
        "auth",
        "userinfo",
        "static/x",
        "static%2Fx",
        "static/css/x%2F..%2F..%2F..%2Fauth",
        "auth%2F..%2Fstatic%2Fx",
        "x/%2e%2e/static/css/all.min.css",
        "x%2F..%2Fsign_out",
        "sign_out/x",
        "sign_out%2Fx",
        "startx",
    ):
        assert not passed.search(f"/p/oauth2/{page}"), page
    proxied = inside[inside.index("reverse_proxy @oauth2 ") : inside.index("forward_auth ")]
    for header in ("Authorization", "X-Auth-Request-*", "Gap-Auth"):
        assert f"header_down -{header}\n" in proxied, header


@pytest.mark.oracle("standard")
def test_each_sign_in_opens_a_session_of_its_own():
    """oauth2-proxy saves a new session under the ticket of the session cookie the callback carries (v7.15.6
    pkg/sessions/persistence/manager.go, Save): a copy of that cookie would then open the new session."""
    inside = _inside_the_prefix()
    assert "@callback path /{$XERSCOPE_PATH}/oauth2/callback\n" in inside
    assert 'request_header @callback Cookie "__Host-xerscope=[^;]*" ""\n' in inside
    assert inside.index("request_header @callback") < inside.index("reverse_proxy @oauth2 ")


@pytest.mark.oracle("standard")
def test_the_session_is_held_by_the_server_in_a_store_only_oauth2_proxy_reaches():
    """OWASP ASVS 5.0.0 7.4.1: a session the server holds ends for every copy of its cookie. The store has no
    plain port, speaks TLS 1.3, writes nothing to a disk (a restart brings no ended session back) and has no
    account but oauth2-proxy's (13.2.2: its keys and the four commands it needs)."""
    flags = _flags("oauth2-proxy")
    assert flags["session-store-type"] == "redis" and flags["redis-connection-url"] == "rediss://sessions:6379"
    assert flags["redis-ca-path"] == "/pki/ca.crt" and "redis-insecure-skip-tls-verify" not in flags
    store = _service((ROOT / "deploy" / "compose.yaml").read_text(), "sessions")
    lines = store[store.index("command: [") : store.index("    user:")].split("\n")[1:-2]
    items = [item for line in lines for item in re.findall(r'("[^"]*"|[^\s,"#]+),', line.split("#")[0])]
    options = dict(zip(items[1::2], (item.strip('"') for item in items[2::2]), strict=True))
    assert options["--port"] == "0" and options["--tls-protocols"] == "TLSv1.3"
    assert options["--save"] == "" and options["--appendonly"] == "no"
    assert options["--aclfile"] == "/run/secrets/sessions_acl" and "--requirepass" not in options
    assert "ports:" not in store and "/data:" not in store.replace("- /data:uid", "")


@pytest.mark.oracle("property")
def test_the_sessions_script_writes_a_password_and_its_hash(tmp_path):
    """sessions.sh: the password for oauth2-proxy, its SHA-256 for Valkey's one account, both mode 600."""
    import os
    import shutil
    import stat
    import subprocess

    if not shutil.which("openssl") or not hasattr(os, "geteuid") or os.geteuid() != 0:
        missing("root", "sessions.sh needs openssl and root (it gives the files to the containers' account)")
    (tmp_path / "secrets").mkdir()
    shutil.copy(ROOT / "deploy" / "sessions.sh", tmp_path / "sessions.sh")
    subprocess.run(["sh", "sessions.sh"], cwd=tmp_path, check=True, capture_output=True)
    client, acl = tmp_path / "secrets" / "sessions_client", tmp_path / "secrets" / "sessions_acl"
    password = re.fullmatch(r'redis_password = "([0-9a-f]{64})"\n', client.read_text()).group(1)
    command = ["openssl", "dgst", "-sha256", "-r"]  # another program than the script's sha256sum
    digest = subprocess.run(command, input=password.encode(), check=True, capture_output=True).stdout.decode()[:64]
    rules = f"user oauth2 on #{digest} ~__Host-xerscope-* +get +set +del +ping"
    assert acl.read_text() == f"user default off\n{rules}\n"
    for path in (client, acl):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600 and path.stat().st_uid == 65532


@pytest.mark.oracle("standard")
def test_pocket_id_s_session_ends_with_the_redirect_to_the_app():
    """OWASP ASVS 5.0.0 7.4.1: signing out of the app does not reach Pocket ID, so its cookie is expired on the
    answer that sends the reader back to the app. Without the app's name the match is never true, and nothing
    would say so: compose refuses to start caddy-auth without it."""
    caddy = (ROOT / "deploy" / "Caddyfile.auth").read_text()
    rule = re.search(r"header /authorize \{\s*match header Location (\S+)\s*\+Set-Cookie \"([^\"]+)\"\s*\}", caddy)
    assert rule.group(1) == "https://{$XERSCOPE_HOST}/*"
    assert rule.group(2) == "__Host-access_token=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Lax"
    assert rule.end() < caddy.index("reverse_proxy https://idp:1411")
    service = _service((ROOT / "deploy" / "compose.yaml").read_text(), "caddy-auth")
    assert "XERSCOPE_HOST: ${XERSCOPE_HOST:?" in service


GUIDES = ("it-deployment-guide.md", "it-deployment-guide.fr.md")


def _mounts(compose: str) -> set[tuple[str, str]]:
    """(service, ``source:target``) for every volume of every service of a compose file, comments out."""
    text = re.sub(r"(?m)(^|\s)#.*$", "", compose)
    services = text[text.index("\nservices:") : text.index("\nvolumes:")] if "\nvolumes:" in text else text
    found = set()
    for service in re.findall(r"(?m)^  ([\w-]+):\s*$", services):
        lists = re.findall(r"(?m)^    volumes:.*\n((?:^ {6,}.*\n|^\s*\n)+)", _service(services, service) + "\n")
        block = "".join(lists)
        found |= {(service, mount) for mount in re.findall(r"(?m)^\s+- (\S+?:/[^\s:]*)(?::ro)?\s*$", block)}
        binds = re.findall(r"type: bind\s+source: (\S+)\s+target: (\S+)", block)
        found |= {(service, f"{source}:{target}") for source, target in binds}
    return found


@pytest.mark.oracle("property")
@pytest.mark.parametrize("guide", GUIDES)
def test_each_it_guide_lists_every_mount_of_the_remote_stack(guide):
    """An IT department reviews the host's folders from the guide's table of mounts: none may be missing."""
    mounts = _mounts((ROOT / "deploy" / "compose.yaml").read_text())
    assert ("caddy", "./caddy-data/app:/data") in mounts and ("pocket-id", "./pki/idp.key:/pki/idp.key") in mounts
    rows = [
        line
        for line in (ROOT / "docs" / guide).read_text(encoding="utf-8").split("\n")
        if "`deploy/compose.yaml`" in line
    ]
    missing = [
        (service, mount)
        for service, mount in sorted(mounts)
        if not any(f"`{service}`" in row and f"`{mount}`" in row for row in rows)
    ]
    assert not missing, missing


@pytest.mark.oracle("property")
@pytest.mark.parametrize("guide", GUIDES)
def test_no_it_guide_describes_the_shared_password(guide):
    """ADR-0031 replaced basic_auth and its one login: nothing of them is left to read as current."""
    text = (ROOT / "docs" / guide).read_text(encoding="utf-8")
    assert not [word for word in ("basic_auth", "XERSCOPE_USER", "PASSWORD_HASH") if word in text]


def _variables_named_in_the_sources() -> set[str]:
    """Return each XERSCOPE_ environment variable a string of src/ names, whether read directly or by a constant."""
    strings = [
        node.value
        for file in (ROOT / "src").rglob("*.py")
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    return {string for string in strings if re.fullmatch(r"XERSCOPE_[A-Z_]+", string)}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("guide", "heading"),
    [(GUIDES[0], "### Settings read by the app"), (GUIDES[1], "### Réglages lus par l'application")],
)
def test_each_it_guide_names_every_variable_of_the_app(guide, heading):
    """The section of the app's settings is what an IT department reviews: no variable of src/ is left out."""
    text = (ROOT / "docs" / guide).read_text(encoding="utf-8")
    section = text.split(heading, 1)[1].split("\n### ", 1)[0]
    variables = _variables_named_in_the_sources()
    assert {"XERSCOPE_DATA", "XERSCOPE_LOAD_WORKERS", "XERSCOPE_ISSUER"} <= variables
    missing_rows = sorted(name for name in variables if f"`{name}`" not in section)
    assert not missing_rows, missing_rows


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("guide", "heading", "next_heading"),
    [
        ("it-deployment-guide.md", "### Remove the application", "\n## "),
        ("it-deployment-guide.fr.md", "### Supprimer l'application", "\n## "),
    ],
)
def test_removing_the_stack_names_every_volume_and_folder_it_writes(guide, heading, next_heading):
    """What is left on a host after the removal holds keys and personal data."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text()
    text = (ROOT / "docs" / guide).read_text(encoding="utf-8")
    steps = text[text.index(heading) : text.index(next_heading, text.index(heading))]
    volumes = re.findall(r"(?m)^  ([\w-]+):", compose[compose.index("\nvolumes:") : compose.index("\nsecrets:")])
    assert set(volumes) == {"tailscale-state", "tailscale-auth-state", "issuer-keys"}
    folders = ("secrets/", "pki/", "readers/", "pocket-id-data/", "caddy-data/", ".env")
    missing = [name for name in [*volumes, *folders] if f"`{name}`" not in steps]
    assert not missing, missing


def _row(page: str, start: str) -> str:
    """Return the line of the document ``page`` that begins with ``start``."""
    lines = (ROOT / "docs" / page).read_text(encoding="utf-8").splitlines()
    return next(line for line in lines if line.startswith(start))


@pytest.mark.oracle("property")
def test_a_replacement_node_starts_once_the_old_machine_is_gone():
    """Tailscale names a new machine `<name>-1` while another holds the name, and keeps that name afterwards
    (https://tailscale.com/docs/concepts/machine-names): the public URL, the certificate and the passkeys
    are tied to the name, so every procedure that replaces a node removes the old machine before it starts
    the new one, and says what to do with a `-1`."""
    row = _row("deploy.md", "| new Tailscale key |")
    steps = ["docker compose down", "remove the old machine", "docker volume rm", "docker compose up -d", "`-1`"]
    assert [step for step in steps if step in row] == steps
    assert sorted(steps, key=row.index) == steps
    for volume, key in (("tailscale-state", "TS_AUTHKEY"), ("tailscale-auth-state", "TS_AUTHKEY_AUTH")):
        assert f"xerscope_{volume}" in row and f"`{key}`" in row
    assert "Edit machine name" in _row("deploy.md", "| old node still listed")
    for page, lost, gone, start in (
        ("it-deployment-guide.md", "If a Tailscale volume is", "remove the old node", "Then start the stack"),
        ("it-deployment-guide.fr.md", "volume Tailscale est perdu", "retirez l'ancien nœud", "Démarrez ensuite"),
    ):
        text = " ".join((ROOT / "docs" / page).read_text(encoding="utf-8").split())
        restore = text[text.index(lost) :]
        assert 0 < restore.index(gone) < restore.index(start) < 600 and "`-1`" in restore[:600], page


@pytest.mark.oracle("property")
def test_the_flow_matrix_has_a_pull_for_each_registry_of_the_stack():
    """ "A flow that no table lists is not needed by the shipped files": each registry a default image of
    deploy/compose.yaml comes from has its pull row in table 12 of both IT guides, so that a firewall opened
    from the matrix lets `docker compose pull` through. Valkey comes from Docker Hub whatever serves the rest."""
    compose = (ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8")
    images = re.findall(r"^\s+image: \$\{\w+:-([\w.-]+)/", compose, flags=re.MULTILINE)
    assert set(images) == {"ghcr.io", "docker.io"}
    for page, store in (
        ("it-deployment-guide.md", "session store"),
        ("it-deployment-guide.fr.md", "magasin de sessions"),
    ):
        lines = (ROOT / "docs" / page).read_text(encoding="utf-8").splitlines()
        pulls = [line for line in lines if "`docker compose pull` |" in line]
        assert any("`ghcr.io`" in line for line in pulls), page
        own = [line for line in pulls if "`ghcr.io`" not in line]
        assert len(own) == 1 and "Docker Hub" in own[0], page
        assert store in own[0] and "`XERSCOPE_SESSIONS_IMAGE`" in own[0], page


@pytest.mark.oracle("property")
def test_a_new_prefix_also_changes_the_callback_url():
    """compose.yaml builds oauth2-proxy's redirect URL from XERSCOPE_PATH; Pocket ID refuses any other callback."""
    assert "/${XERSCOPE_PATH}/oauth2/callback" in (ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8")
    assert "callback URL" in _row("deploy.md", "| new prefix |")


@pytest.mark.oracle("standard")
def test_an_image_that_upgrades_its_packages_is_published_without_the_build_cache():
    """A cached ``RUN apk upgrade`` keeps the packages of the day it was first run (Docker, Build cache
    invalidation: the cache of a RUN is not invalidated by itself), while the image tests.yml scans is built
    with an empty cache."""
    image = _workflow("image.yml")
    matrix = re.findall(r"- \{ image: ([\w-]+), context: \S+, file: (\S+) \}", image)
    assert len(matrix) == 5
    upgrading = {name for name, file in matrix if "apk upgrade" in (ROOT / file).read_text(encoding="utf-8")}
    fresh = re.search(r"^          no-cache: \$\{\{ (.+) \}\}$", image, re.M).group(1)
    assert set(fresh.split(" || ")) == {f"matrix.image == '{name}'" for name in upgrading}


def _run_blocks(workflow: str) -> list[list[str]]:
    """Return the lines of each `run: |` block of a workflow, stripped."""
    blocks = re.findall(r"^( +)(?:- )?run: \|[^\n]*\n((?:\1 .*\n|\n)+)", workflow, re.M)
    return [[line.strip() for line in body.splitlines()] for _, body in blocks]


@pytest.mark.oracle("standard")
def test_no_check_of_a_workflow_step_is_ignored_by_bash():
    """GitHub runs a step with `bash -e`, which does not stop on a command inverted with "!" (ShellCheck SC2251)
    nor on the first of `a && b`: such a check passes unless it is the last line. A wait loop may end its
    `&&` chain with `break`."""
    ignored = []
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for line in (line for block in _run_blocks(path.read_text(encoding="utf-8")) for line in block):
            is_unstopped_pair = re.search(r"\bgrep [^|]*&& *grep ", line) and not line.endswith("&& break")
            if line.startswith("! ") or is_unstopped_pair:
                ignored.append(f"{path.name}: {line}")
    assert not ignored


@pytest.mark.oracle("standard")
def test_every_script_run_by_its_shebang_is_checked_out_with_lf():
    """A carriage return ends up in the interpreter's name (`env: 'python3\\r'`); git converts a file whose
    attributes set no end of line when the host's core.autocrlf says so (git documentation, gitattributes)."""
    listed = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    scripts = [name for name in listed.splitlines() if (ROOT / name).read_bytes().startswith(b"#!")]
    assert "deploy/logs/certificates.py" in scripts
    attributes = subprocess.run(
        ["git", "check-attr", "eol", "--", *scripts], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    assert [line for line in attributes.splitlines() if not line.endswith(": eol: lf")] == []


@pytest.mark.oracle("property")
def test_the_keys_of_an_interrupted_script_stay_out_of_git():
    """pki.sh and certs.sh write in `<folder>.new` and rename at the end: a run that fails leaves private keys
    there."""
    keys = ["deploy/pki.new/ca.key", "deploy/pki.new/app.key", "deploy/logs/log-pki.new/app/tls.key"]
    ignored = subprocess.run(
        ["git", "check-ignore", "--no-index", *keys], check=False, cwd=ROOT, capture_output=True, text=True
    )
    assert ignored.stdout.split() == keys


@pytest.mark.oracle("property")
def test_notice_names_the_fonts_the_app_ships():
    """NOTICE gives one line per family served from app/static/, opening with the copyright of the licence
    file beside it."""
    static = ROOT / "src" / "xerscope" / "app" / "static"
    licences = sorted(static.glob("OFL-*.txt"))
    assert {font.name.split("-")[0] for font in static.glob("*.woff2")} == {path.stem[4:] for path in licences}
    holder = re.compile(r"Copyright \d+ (The .+? Authors|IBM Corp\.)")
    holders = [holder.match(path.read_text(encoding="utf-8")).group() for path in licences]
    bundled = (ROOT / "NOTICE").read_text(encoding="utf-8").split("Bundled fonts")[1]
    lines = [line for line in bundled.splitlines() if line.startswith("- ")]
    assert len(lines) == len(holders)
    for expected, line in zip(holders, lines, strict=True):
        assert line.endswith(expected), expected


def _step(workflow: str, name: str) -> str:
    """Return the step of a workflow that opens with this name, up to the next one."""
    step = workflow[workflow.index(f"      - name: {name}") :]
    end = step.find("\n      - ", 1)
    return step if end < 0 else step[:end]


@pytest.mark.oracle("property")
def test_a_version_tag_outside_main_publishes_nothing(tmp_path):
    """docs/deploy.md §7: only a tag on main publishes a version. The publish job asks git before it logs in
    anywhere; the command of the step is run here in a repository with a commit beside main."""
    image = _workflow("image.yml")
    step = _step(image, "A version tag is on main")
    assert "\n        if: github.ref_type == 'tag'\n" in step
    assert "fetch-depth: 0" in image and image.index(step) < image.index("docker/login-action@")
    command = re.search(r"^        run: (.+)$", step, re.M).group(1)
    git = ["git", "-C", str(tmp_path), "-c", "user.name=ci", "-c", "user.email=ci@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "on main"], check=True)
    subprocess.run([*git, "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
    assert subprocess.run([_bash(), "-ec", command], check=False, cwd=tmp_path).returncode == 0
    subprocess.run([*git, "checkout", "-q", "-b", "beside"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "not on main"], check=True)
    assert subprocess.run([_bash(), "-ec", command], check=False, cwd=tmp_path).returncode != 0


@pytest.mark.oracle("standard")
def test_no_secret_is_given_to_a_whole_job():
    """A job's or a workflow's `env` reaches every step and every action of it (engineering standards, PRIV-06).
    The Docker Hub login is conditioned on the yes or no of one step, which never holds the token itself."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        for indent in ("", "    "):
            for block in re.findall(rf"^{indent}env:\n((?:{indent}  .*\n)+)", text, re.M):
                assert "secrets." not in block, path.name
    image = _workflow("image.yml")
    assert re.findall(r"secrets\.DOCKERHUB_TOKEN(?! != '')", image) == ["secrets.DOCKERHUB_TOKEN"]  # the login's
    assert "\n          WANTED: ${{ secrets.DOCKERHUB_TOKEN != '' }}\n" in image
    assert "\n      - if: steps.dockerhub.outputs.wanted == 'true'\n" in image


@pytest.mark.oracle("standard")
def test_each_publication_waits_for_an_approval():
    """The publish job names the environment `publish`, whose required reviewer the maintainer sets on GitHub
    (docs/deploy.md §7). The keyword goes in the called workflow: the job that calls it cannot take it
    (GitHub Docs, "Reuse workflows")."""
    image = _workflow("image.yml")
    job = image[image.index("\n  publish:") : image.index("\n    steps:")]
    assert job.endswith("\n    environment: publish")
    caller = _workflow("tests.yml")
    assert "environment:" not in caller[caller.index("\n  publish:") :]
    guide = (ROOT / "docs" / "deploy.md").read_text(encoding="utf-8")
    assert "Settings → Environments → `publish`" in guide and "Required reviewers" in guide


def _jobs(workflow: str) -> dict[str, str]:
    """Return the text of each job of a workflow, by its name."""
    parts = re.split(r"^  ([\w-]+):\n", workflow[workflow.index("\njobs:\n") :], flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


@pytest.mark.oracle("standard")
def test_every_job_declares_its_permissions_and_its_cache_access():
    """Engineering standards PRIV-06. A called workflow that asks for more cache access than its caller's job
    grants does not start (GitHub Docs, Dependency caching reference): the two say the same."""
    modes = {}
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"^permissions: (read|write)-all", text, re.M), path.name
        for name, job in _jobs(text).items():
            assert "\n    permissions:\n" in f"\n{job}", (path.name, name)
            mode = re.search(r"^    cache-mode: (none|read|write)\b", job, re.M)
            assert mode, (path.name, name)
            modes[path.name, name] = mode.group(1)
            # a job that restores or saves a cache says so
            if re.search(r"cache-to:|actions/cache@|astral-sh/setup-uv@|codeql-action/init@", job):
                assert mode.group(1) == "write", (path.name, name)
            elif "cache-from:" in job:
                assert mode.group(1) == "read", (path.name, name)
            elif "uses: ./" not in job:
                assert mode.group(1) == "none", (path.name, name)
    assert modes["tests.yml", "publish"] == modes["image.yml", "publish"]


@pytest.mark.oracle("standard")
def test_a_release_image_is_built_from_no_imported_cache():
    """A cache is what an earlier run left (GitHub Docs, Dependency caching reference, cache poisoning): the
    image a version tag names takes no layer from one."""
    imported = "cache-from: ${{ github.ref_type != 'tag' && format('type=gha,scope={0}', matrix.image) || '' }}"
    assert f"\n          {imported}\n" in _workflow("image.yml")


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "workflow, step, checker",
    [
        ("values.yml", "Moved values against the base of the pull request", "check_value_justification.py"),
        ("tests.yml", "Every definition is the one the base has, wherever it now lives", "same_code.py"),
    ],
)
def test_a_gate_runs_the_checker_of_the_base_branch(tmp_path, workflow, step, checker):
    """Engineering standards ADP-17. The commands of the step run here on a pull request that empties the
    checker and adds a module named after a standard one beside it: the base's checker still refuses."""
    run_key = _step(_workflow(workflow), step).split("\n        run: ", 1)[1]
    lines = run_key.split("\n")
    commands = [line.strip() for line in lines[1:]] if lines[0] == "|" else lines[:1]
    git = ["git", "-C", str(tmp_path), "-c", "user.name=ci", "-c", "user.email=ci@example.com"]
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / checker).write_text("import tomllib\nraise SystemExit('refused')\n", encoding="utf-8")
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "base"], check=True)
    (scripts / checker).write_text("", encoding="utf-8")
    (scripts / "tomllib.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "pull request"], check=True)
    script = "\n".join(commands).replace("python3", f'"{Path(sys.executable).as_posix()}"')
    run = subprocess.run([_bash(), "-ec", script], check=False, cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode == 1 and "refused" in run.stderr, run.stderr


@pytest.mark.oracle("standard")
def test_ci_sees_a_session_end_with_its_cookie(monkeypatch):
    """ASVS 7.3.2: the signed-in run shortens the cookie in a copy of compose.yaml, never in the file, and
    nothing else of it."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from signed_in import shortened

    compose = (ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8")
    short = shortened(compose)
    changed = [pair for pair in zip(compose.splitlines(), short.splitlines(), strict=True) if pair[0] != pair[1]]
    assert [after.split("#")[0].strip() for _, after in changed] == ["- --cookie-expire=1m"]
    with pytest.raises(ValueError):
        shortened(short)  # no 8 h left to shorten: the run must not pass without its short cookie
    script = (ROOT / "scripts" / "signed_in.py").read_text(encoding="utf-8")
    assert "\n    session_expires(people[READER], stack, check)  # last" in script


@pytest.mark.oracle("property")
def test_the_copy_of_compose_yaml_with_a_short_cookie_is_removed(monkeypatch, tmp_path):
    """The run also starts from deploy/ outside CI: a copy left there could be committed."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import signed_in

    shutil.copy(ROOT / "deploy" / "compose.yaml", tmp_path)
    monkeypatch.chdir(tmp_path)

    def docker_fails(command, **options):
        assert (tmp_path / "compose.expiry.yaml").exists()
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(signed_in.subprocess, "run", docker_fails)
    with pytest.raises(subprocess.CalledProcessError):
        signed_in.session_expires(None, None, None)
    assert [path.name for path in tmp_path.iterdir()] == ["compose.yaml"]


@pytest.mark.oracle("property")
def test_the_mpxj_scheduler_used_is_the_pinned_one_and_no_other(tmp_path):
    """tests/conftest.py, with another commit's jar beside the pinned one, sorting after it or alone."""
    from reference.mpxj_cpm import JAR

    shutil.copytree(ROOT / "tests" / "reference", tmp_path / "reference", ignore=shutil.ignore_patterns("data"))
    shutil.copy(ROOT / "tests" / "conftest.py", tmp_path)
    data = tmp_path / "reference" / "data"
    data.mkdir()
    (data / "mpxj-cpm-fffffff.jar").touch()
    code = "import os, conftest; print(os.environ.get('XERSCOPE_MPXJ_CPM_JAR', 'none'))"
    env = {name: value for name, value in os.environ.items() if name != "XERSCOPE_MPXJ_CPM_JAR"}
    env["PYTHONPATH"] = os.pathsep.join([str(tmp_path), str(ROOT / "src")])

    def chosen():
        done = subprocess.run(
            [sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    assert chosen() == "none"
    (data / JAR.name).touch()
    assert chosen() == str(data / JAR.name)


@pytest.mark.oracle("property")
def test_the_cache_of_the_crosscheck_job_is_keyed_on_the_scheduler_pin():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    job = workflow.split("\n  crosscheck:", 1)[1]
    key = next(line for line in job.splitlines() if "key: reference-" in line)
    assert "'tests/reference/mpxj_cpm.py'" in key
