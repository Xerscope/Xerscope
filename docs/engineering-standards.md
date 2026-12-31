# Engineering standards

One page that lists every rule the project applies, where it comes from, where it applies and
what makes it hold. It adds no rule of its own: each rule stays written once, in the file the
**Source** column names ([CONTRIBUTING.md](../CONTRIBUTING.md), [docs/standards.md](standards.md),
an [ADR](adr/README.md), [SECURITY.md](../SECURITY.md)), and this page points to it. Where those
files disagree, section 10 says which one wins.

`tests/test_engineering_standards.py` holds this page: each identifier is defined once, each
guard it cites exists, and each enforced rule appears in the matrix of section 10.

## 1. How a rule is written

One row per rule: **ID** (defined in this file only), **Rule** (one sentence), **Source** (the
file, ADR or external text that states it), **Applies to**, **Guard** (what fails when the rule
is broken).

A guard is one of:

- a test: `tests/test_x.py` or `tests/test_x.py::test_name`;
- a CI job: `workflow.yml:job` (for example `tests.yml:lint`);
- a script or file that a job runs: `scripts/x.py`;
- **Review**, when no machine can check the rule (named as such, never implied).

A rule whose guard is missing or only partial is not listed as enforced: it sits in section 11,
*Adopted, not enforced*, with the guard planned for it. A row moves up once its guard lands.

Security rows state the rule, never a gap in it. Gaps are reported privately (SECURITY.md).

## 2. Evidence and decisions

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| EVD-01 | Every expected value names its origin with an oracle marker of a known kind. | ADR-0008; CONTRIBUTING.md | `tests/` | `tests/conftest.py` (unknown kind stops the run); `tests.yml:oracle-report` reports, gates nothing |
| EVD-02 | Order of trust: P6 first (held-out corpus, P6 exports, P6 reports), then the official text of the standard, then MPXJ, then a hand calculation; xerscope's own output is never evidence. | ADR-0008 | every expected value | `tests/test_p6_heldout.py::test_share_of_values_identical_to_p6_never_drops`; Review |
| EVD-03 | A computed value moves only with a test that fails before, passes after, and its evidence. | CONTRIBUTING.md rule 3; ADR-0008 | `src/` | `values.yml:value-justification`; `tests/test_check_value_justification.py` |
| EVD-04 | A golden value that moves has its line in the pull request description; a change of `tests/golden/pages.json` is reviewed from its diff. | ADR-0011 | `tests/golden/standards.json` | `tests/test_check_value_justification.py::test_a_moved_golden_value_needs_its_line`; `tests/test_characterization.py` |
| EVD-05 | Ratchets only move up: `FLOORS`, mutation score, fitness, docstring debt. | ADR-0008, ADR-0012, ADR-0013 | `tests/`, `scripts/` | `tests/test_check_value_justification.py::test_a_floor_lowered_or_removed_fails_even_when_justified`; `tests/test_check_value_justification.py::test_a_test_ceiling_loosened_fails_even_when_justified`; `tests/test_mutation.py::test_lower_score_fails_even_with_more_mutants_killed`; `tests/test_fitness.py`; `tests/test_docstrings.py::test_docstring_debt_only_shrinks`; `tests/test_readable_code.py` |
| EVD-06 | A behaviour no source settles is written down as an open question, not guessed. | CONTRIBUTING.md rule 2 | checks, CPM | `src/xerscope/crosscheck.py` (`UNRESOLVED`); Review |
| EVD-07 | A technical change is presented as Problem / Options / Choice / Verification before it is coded; the decision becomes an ADR. | CONTRIBUTING.md; `docs/adr/README.md` | library, algorithm, CI, security, deployment | Review |

## 3. Domain

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| DOM-01 | Calculation behaviour follows P6 Professional 24 and 26.8, 26.8 where they differ; checks follow the P6 Check Schedule help, DCMA DECM v8.0 or DCMA 14-Point (EA PAM 200.1); Integrity follows the P6 scheduling log. | CONTRIBUTING.md rule 2; ADR-0005; `docs/standards.md` | `analysis/`, `standards/` | `tests/test_p6_heldout.py`; `tests/test_p6_check_schedule.py`; `tests/test_standards_conformity.py` |
| DOM-02 | Each metric names its source in the TOML `source` field and in the docstring of its function. | CONTRIBUTING.md rule 2; ADR-0009 | `standards/*.toml`, checks | `tests/test_standards_conformity.py` |
| DOM-03 | Identity is `task_code` (Activity ID), never `task_id`. | ADR-0003 | model, analyses, pages | Review |
| DOM-04 | Durations and floats are stored in hours; `_d` columns are working days of the activity's own calendar. | ADR-0004 | model, analyses | `tests/test_calendar_and_standards.py`; `tests/test_model.py` |
| DOM-05 | A difference between standards is a TOML parameter, never an `if standard == ...` branch. | ADR-0009; CONTRIBUTING.md | `analysis/quality/rules.py`, `standards/` | `tests/test_custom_standard_equals_p6.py`; Review |
| DOM-06 | Every number is traced: named population, formula, explanation. | ADR-0010 | analyses, pages | `tests/test_explain.py` |
| DOM-07 | The CPM engine is the project's own and is held to P6 on the held-out corpus and crosschecked with MPXJ. | ADR-0007 | `analysis/schedule/cpm/`, `xer/calendar/` | `tests/test_p6_heldout.py`; `tests/test_crosscheck_mpxj.py`; `tests.yml:crosscheck` |
| DOM-08 | Earned value follows EIA-748 terms; Earned Schedule (Lipke) is an extension, not an EVMS metric. | `docs/formulas.md` | `analysis/against_baseline/evm/` | `tests/test_earned_schedule.py`; `tests/test_evm_weekly.py` |

Open questions (2026-12-14), each to be settled by the reading named:

| ID | Question | What would settle it |
|---|---|---|
| Q-01 | Denominator of the BEI of P6-13. | A P6 Check Schedule report on a hand-built schedule |
| Q-02 | Origin of the cumulative SPI after a re-plan. | The EVMSIG text on re-plan, then a maintainer decision |
| Q-03 | Planned value of activities deleted between two updates. | EIA-748 intent guide; maintainer decision |
| Q-04 | Four population differences between the P6 EPPM help and 101248, listed in `docs/standards.md` (P6 Check Schedule). | A P6 Professional Check Schedule report showing each |
| Q-06 | Float of the driving path, aligned on P6 or not. | A P6 Professional reading on a hand-built schedule |

Settled by the maintainer: the near-critical set ends at 10 working days of total float, xerscope's own choice with
no standard behind it (`config.Settings.near_critical_float_days`); where P6 Professional 24 and 26.8
differ, what 26.8 computes is the reference (section 10, D1).

## 4. Architecture

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| ARC-01 | Layers import one way: `xer` → `analysis` → `viz` → `app`. | ADR-0001; `docs/architecture.md` | `src/` | `tests/test_architecture.py::test_layer_imports_match_the_architecture_doc` |
| ARC-02 | App modules import one way, and a page reads each name from its module. | ADR-0016; `docs/architecture.md` | `src/xerscope/app/` | `tests/test_architecture.py::test_the_app_modules_import_one_way_and_the_pages_read_each_name_from_its_module` |
| ARC-03 | The parser keeps strings; the model types them; loading raises `XerError` and nothing else. | ADR-0002 | `xer/` | `tests/test_parser.py`; `tests/test_fuzz_parser.py` |
| ARC-04 | A change goes where the table "Where a change goes" puts it (P6 meaning in `xer/model/`, a chart in `viz/`, a page composes and computes nothing). | CONTRIBUTING.md | `src/` | `tests/test_architecture.py`; Review |
| ARC-05 | A refactor only moves code; a change of behaviour is another pull request. | ADR-0012 | `src/` | `scripts/same_code.py`; `tests/test_same_code.py` |
| ARC-06 | No structural clone. | ADR-0012 | `src/` | `scripts/duplication.py`; `tests/test_duplication.py` |
| ARC-07 | Refused designs: plugins, dependency injection, an ORM, async, a generic metric engine. | CONTRIBUTING.md rule 4 | `src/` | Review |
| ARC-08 | A page or a command uses the calculations declared for it, and a public calculation is used by one of them. | ADR-0059 | `src/` | `docs/architecture.toml`; `tests/test_declared_architecture.py::test_the_code_is_as_declared` |

## 5. Code design and readability

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| COD-01 | PEP 8 layout and names, PEP 257 docstrings; no name hides a built-in. | CONTRIBUTING.md, Names | `src/`, `tests/`, `scripts/` | `tests.yml:lint` (`ruff check`, `ruff format --check`) |
| COD-02 | Cognitive and cyclomatic complexity at most 15, maintainability rank A; the debt never grows. | CONTRIBUTING.md, Reading 2; ADR-0012 | `src/` | `tests.yml:fitness`; `scripts/fitness.py`; `tests/test_fitness.py` |
| COD-03 | A docstring says what comes out, 12 lines at most, and names only files and names that exist. | CONTRIBUTING.md, Reading 3 | `src/` | `tests/test_docstrings.py::test_no_new_docstring_over_the_limit`; `tests/test_docstrings.py::test_docstrings_cite_names_and_files_that_exist` |
| COD-04 | No dead code. | CONTRIBUTING.md, Verification | `src/` | `tests.yml:lint` (vulture) |
| COD-05 | One function does one thing; one or two levels of nesting; nothing clever where plain works; whole-word names with their unit. | CONTRIBUTING.md, Readable code and Names | every line written or touched | `tests/test_readable_code.py` (nesting, nested comprehensions and conditionals, one-letter names, `df`, hidden built-ins, yes/no names; debts that only go down); Review |
| COD-06 | A rewrite for readability changes no result and states the proof. | CONTRIBUTING.md, Reading 6 | `src/` | `tests/test_characterization.py`; `scripts/same_code.py`; Review |
| COD-07 | Read what exists before writing: reuse the named helpers (populations, `flagged_activities`, `ui.table`, `csv_download`, chart helpers). | CONTRIBUTING.md rule 5 | `src/` | `scripts/duplication.py`; Review |
| COD-08 | No new dependency without a reason stated in the pull request. | CONTRIBUTING.md rule 4 | `pyproject.toml`, `uv.lock` | Review |

## 6. Tests

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| TST-01 | Test design names its ISO/IEC/IEEE 29119-4 technique (partitions, boundary values, decision tables, state transitions, metamorphic relations). | CONTRIBUTING.md | `tests/` | Review |
| TST-02 | Missing evidence fails in CI instead of skipping. | ADR-0008; CONTRIBUTING.md, Setup | `tests/` | `tests/test_docker.py::test_ci_cannot_pass_by_skipping_its_evidence` |
| TST-03 | Every built-in standard and every page has a golden; a refactor moves none. | ADR-0011 | `tests/golden/` | `tests/test_characterization.py`; `tests/test_page_golden.py` |
| TST-04 | The XER boundary is fuzzed; the engine has property tests. | ADR-0002, ADR-0007 | `xer/`, `analysis/schedule/cpm/` | `tests/test_fuzz_parser.py`; `tests/test_cpm_properties.py` |
| TST-05 | Mutation score per module never drops. | ADR-0013 | modules in `tests/mutation_baseline.json` | `mutation.yml:mutation`; `scripts/mutation.py`; `tests/test_mutation.py`; a lowered baseline: `values.yml:value-justification` |
| TST-06 | No real schedule in a test: files are built in code or downloaded, checksum-pinned and never vendored. | ADR-0014 | `tests/` | `tests.yml:lint` (no tracked `.xer`, `.parquet`, `.csv`, `.xls(x)`); `tests/reference/sources.py` |
| TST-07 | A bug fix starts with the test that reproduces it, red before the fix. | CONTRIBUTING.md | `tests/` | `values.yml:value-justification` for moved values; Review |
| TST-08 | A test that fixes a value is written blind (source, contract and public API only), and a new or rewritten test is proven by a planted defect, named in the pull request. | CONTRIBUTING.md, Verification; ADR-0013 | `tests/` | `.github/pull_request_template.md` (checklist); Review |

## 7. Security

### 7.1 Application and deployment

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| SEC-01 | The scope and the reporting channel are those of SECURITY.md (ASVS 5.0.0 as the requirement list). | SECURITY.md | app, `deploy/` | Review |
| SEC-02 | A crafted `.xer` or P6 XML file does no more than fail to load. | SECURITY.md; ADR-0002 (CWE-20) | `xer/` | `tests/test_fuzz_parser.py`; `tests/test_parser.py` |
| SEC-03 | Every CSV leaving the app is neutralised against formula injection, through one writer. | ADR-0023 (CWE-1236) | `csv_safe.py`, downloads | `tests/test_downloads.py::test_csv_bytes_is_the_only_csv_writer`; `tests/test_downloads.py::test_every_csv_path_writes_the_same_bytes` |
| SEC-04 | Downloads are anonymised by default; no original project identifier is left. | ADR-0015 | downloads, CLI export | `tests/test_anonymize.py::test_no_original_project_id_is_left_in_any_anonymous_output` |
| SEC-05 | A folder typed in the app, and each file of it, is read only under the allowed root, links resolved first: a link to a file outside it is refused (CWE-59). | ADR-0029 | Files window | `tests/test_folder_root.py::test_a_folder_under_the_root_is_accepted_and_one_outside_or_climbing_out_is_not`; `tests/test_folder_root.py::test_a_link_inside_the_root_is_followed_before_the_check`; `tests/test_folder_root.py::test_a_link_to_a_file_outside_the_root_is_refused_with_the_reason`; `tests/test_folder_root.py::test_a_link_put_in_place_after_the_check_is_not_followed` |
| SEC-06 | Remote readers sign in with their own passkey; the reader comes from an ID token the app verifies; a sign-in without a reader is refused. | ADR-0031 | `app/access/sign_in.py`, `deploy/` | `tests/test_sign_in.py`; `tests/test_docker.py::test_oauth2_proxy_signs_readers_in_with_pkce_nonce_and_an_absolute_session` |
| SEC-07 | The app binds the loopback; `compose.yaml` publishes on 127.0.0.1 only and `deploy/` publishes no port. | ADR-0024, ADR-0025 | `compose.yaml`, `deploy/` | `tests/test_docker.py::test_compose_publishes_on_loopback_only` |
| SEC-08 | Logs keep no token, no OAuth code or state, no secret prefix and no project code. | ADR-0025, ADR-0031 | `deploy/` | `tests/test_docker.py::test_caddy_logs_keep_no_token_and_no_project_code`; `tests/test_docker.py::test_the_logs_keep_no_oauth_code_or_state`; `tests/test_docker.py::test_ci_fails_when_the_secret_prefix_reaches_the_log` |
| SEC-09 | Static and dependency scanning on every pull request: CodeQL, Bandit (medium and high), pip-audit. | ADR-0028 | `src/`, `uv.lock` | `codeql.yml:analyze`; `tests.yml:audit` |
| SEC-10 | Zero known HIGH or CRITICAL finding with a fix, and no scan exception kept. | ADR-0028 | images | `tests/test_docker.py::test_no_scan_exception_is_kept_and_the_derived_images_carry_their_fixes`; `scanner.yml:trivy`; `scanner.yml:published` |
| SEC-11 | The memory of the time axes is bounded: a file beyond the limit is refused at load or by the recalculation. | ADR-0002 (CWE-770) | `xer/calendar/`, `xer/validate.py` | `tests/test_audit_edges_xer.py::test_a_file_whose_axes_would_fill_the_memory_is_refused_at_load` |
| SEC-12 | The app runs in CI behind the whole stack, with a passkey sign-in; the run is apart from `tests.yml` and gates no publish. | ASVS 5.0.0 V6, V7; ADR-0031 | `deploy/` | `signed-in.yml:signed-in`; `scripts/signed_in.py` |

### 7.2 Supply chain

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| SUP-01 | Python dependencies locked with hashes; installs use `--locked`. | ADR-0026 | `uv.lock` | `tests/test_docker.py::test_image_runs_as_nonroot_from_the_lockfile`; `tests.yml:test` |
| SUP-02 | Base images pinned by digest. | ADR-0026 | `Dockerfile*`, `deploy/` | `tests/test_docker.py::test_base_images_pinned_by_digest`; `tests/test_docker.py::test_caddy_base_images_pinned_by_digest` |
| SUP-03 | CI tools pinned to one release. | ADR-0026 | `.github/workflows/` | `tests/test_docker.py::test_ci_tools_are_pinned_to_one_release` |
| SUP-04 | Dependabot waits a week before a version update; security updates go at once. | ADR-0026; SECURITY.md | `.github/dependabot.yml` | `tests/test_docker.py::test_every_dependabot_version_update_waits_a_week` |
| SUP-05 | Published images carry provenance, an SBOM and an attestation, built only from tested commits. | ADR-0027 (SLSA) | `image.yml` | `tests/test_docker.py::test_published_images_carry_provenance_sbom_and_an_attestation` |

### 7.3 Least privilege

General rule (maintainer, 2026-12-09): every grant (token scope, secret, capability, account,
network, route, file mode, setting) is the smallest that the named operation needs; the operation
is written beside the grant; a grant with no named operation is removed; each narrowing ships
with a test that turns red when the grant widens again. One row per surface; the parts of a
surface not yet guarded are in section 11.

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| PRIV-01 | CI: a job's permissions are the minimum it uses (read-only by default). | this section; ADR-0028 | `codeql.yml`, `scorecard.yml` | `tests/test_docker.py::test_codeql_and_scorecard_run_pinned_with_minimal_permissions` |
| PRIV-02 | Containers: non-root, all capabilities dropped and none given back, no new privileges, writable folders owned by the service user. | ADR-0024 | `compose.yaml`, `deploy/compose.yaml` | `tests/test_docker.py::test_sidecars_hardened`; `tests/test_docker.py::test_image_runs_as_nonroot_from_the_lockfile`; `tests/test_docker.py::test_caddy_image_runs_as_an_ordinary_user_without_file_capability` |
| PRIV-03 | Containers: the public identity node shares no network with the app. | ADR-0031 | `deploy/compose.yaml` | `tests/test_docker.py::test_the_public_identity_node_shares_no_network_with_the_app` |
| PRIV-04 | Identity: Pocket ID answers only through its secret entry or the reader's pass. | ADR-0031 | `deploy/` | `tests/test_docker.py::test_pocket_id_answers_only_through_its_secret_entry_or_its_pass` |
| PRIV-05 | App: files are read only under the allowed root (SEC-05). | ADR-0029 | Files window | `tests/test_folder_root.py` |
| PRIV-06 | CI: every job declares its permissions and its cache access; no secret is in a job's or a workflow's environment. | section 7.3 | `.github/workflows/` | `tests/test_docker.py::test_every_job_declares_its_permissions_and_its_cache_access`; `tests/test_docker.py::test_no_secret_is_given_to_a_whole_job` |

### 7.4 Accessibility

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| ACC-01 | Pages meet WCAG 2.2 A and AA, checked with axe-core on every page. | ADR-0030 | `app/` | `accessibility.yml:accessibility`; `tests/test_accessibility.py`; `scripts/accessibility.py` |

### 7.5 Correspondence with NIS 2 and NIST

ASVS 5.0.0 is the requirement list; a control is written once and mapped. Texts read on
2026-12-09: Directive (EU) 2022/2555 art. 21(2), Regulation (EU) 2024/2690 annex, NIST SP
800-63B-4, NIST SP 800-218 (SSDF). SOC 2 criteria are not mapped here: the AICPA text was not
read.

| Theme | ASVS 5.0.0 | NIS 2 art. 21(2) / 2024/2690 annex | NIST | Rules here |
|---|---|---|---|---|
| Reader authentication, phishing-resistant | V6.3, V6.5, V6.7 | (j); 11.6, 11.7 | 63B §2.2, §3.1.7 | SEC-06 |
| Sessions | V7 | (i), (j) | 63B §5 | section 11 |
| Input handling | V1, V2, V5 | (e) | SSDF PW.5 | SEC-02, SEC-03, SEC-05 |
| Data protection | V14 | (h), (i) | – | SEC-04, PRV-01, ADP-20 |
| Logging | V16 | (b); 3.2 | – | SEC-08 |
| Configuration and supply chain | V13, V15 | (d), (e); 5, 6 | SSDF PO.3, PS.2, PS.3 | SUP-01 to SUP-05, SEC-09, SEC-10 |
| Change management | outside ASVS | (e); 6.4 | SSDF PO.1 | DEL-01 to DEL-05 |

## 8. Delivery

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| DEL-01 | One branch per change, merged through a squash-merged pull request; nothing is pushed to `main`. | CONTRIBUTING.md, Commits and pull requests | repository | Review (branch ruleset, read by the maintainer) |
| DEL-02 | Author and committer are the contributor's own; no tool attribution in commits, title or description. | CONTRIBUTING.md | commits, pull requests | `attribution.yml:attribution` |
| DEL-03 | A pull request description follows the template: problem, change, verification, moved values. | CONTRIBUTING.md | pull requests | `values.yml:value-justification`; `.github/pull_request_template.md` |
| DEL-04 | The whole suite, lint, format, Bandit and vulture pass before a pull request; what was run is reported. | CONTRIBUTING.md, Verification | pull requests | `tests.yml:test`; `tests.yml:lint`; `tests.yml:audit` |
| DEL-05 | Every action of every workflow is pinned by full commit SHA, tag in the comment. | SECURITY.md; ADR-0026 | `.github/workflows/` | `tests/test_docker.py::test_every_workflow_action_is_pinned_by_commit_sha` |
| DEL-06 | A pull request is reviewable: one subject, about 400 lines. | CONTRIBUTING.md | pull requests | Review |

## 9. Data privacy

| ID | Rule | Source | Applies to | Guard |
|---|---|---|---|---|
| PRV-01 | No real schedule, activity name, project code, company name or path enters the repository, a doc, a test, an issue or a commit. | ADR-0014; CONTRIBUTING.md rule 1 | repository | `tests.yml:lint` (no tracked data file); Review for text |
| PRV-02 | Examples carry placeholders only (`<login>`, `<tailnet>`): no real hostname, user name or token. | CONTRIBUTING.md; ADR-0025 | docs, `deploy/` | Review |

## 10. Rule → guard matrix, and where sources differ

### 10.1 Matrix

Every enforced rule above, by the guard that holds it. A guard that fails names the rules it
breaks; a rule held by Review only is listed last.

| Guard | Rules |
|---|---|
| `tests.yml:lint` | COD-01, COD-04, TST-06, PRV-01 |
| `tests.yml:test` (whole suite) | EVD-02, EVD-04, DOM-01, DOM-02, DOM-04, DOM-05, DOM-06, DOM-07, DOM-08, ARC-01, ARC-02, ARC-03, ARC-04, ARC-05, ARC-06, ARC-08, COD-02, COD-03, COD-06, TST-02, TST-03, TST-04, TST-05, SEC-02, SEC-03, SEC-04, SEC-05, SEC-06, SEC-07, SEC-08, SEC-10, SEC-11, COD-05, SUP-01, SUP-02, SUP-03, SUP-04, SUP-05, PRIV-01, PRIV-02, PRIV-03, PRIV-04, PRIV-05, ACC-01, DEL-05, EVD-05, PRIV-06 |
| `tests.yml:fitness` | COD-02 |
| `tests.yml:audit` | SEC-09, DEL-04 |
| `tests.yml:crosscheck` | DOM-07 |
| `tests.yml:oracle-report` and `tests/conftest.py` | EVD-01 |
| `values.yml:value-justification` | EVD-03, TST-07, DEL-03 |
| `attribution.yml:attribution` | DEL-02 |
| `codeql.yml:analyze` | SEC-09 |
| `scanner.yml:trivy`, `scanner.yml:published` | SEC-10 |
| `mutation.yml:mutation` (weekly) | TST-05 |
| `accessibility.yml:accessibility` (weekly) | ACC-01 |
| `signed-in.yml:signed-in` | SEC-12 |
| Review only | EVD-06, EVD-07, DOM-03, ARC-07, COD-07, COD-08, TST-01, TST-08, SEC-01, DEL-01, DEL-06, PRV-02 |

### 10.2 Where sources differ (settled 2026-12-14)

The sources compared: CONTRIBUTING.md, the ADRs, SECURITY.md, the working rules kept outside the
repository for contributors, and the earlier draft of this page. CONTRIBUTING.md wins over the
working rules; an ADR wins over both for what it decided.

| ID | Difference | Settled as |
|---|---|---|
| D1 | P6 reference: CONTRIBUTING.md rule 2 names P6 Professional 24; the working rules name 24 and 26.8 with 26.8 as reference; the held-out corpus is P6 23.12.1 (ADR-0008); P6-01, P6-10a/b are held to a 26.8 report. | Maintainer decision: where 24 and 26.8 differ, what 26.8 computes is the reference (DOM-01); 26.8 reports are P6 evidence under EVD-02. |
| D2 | Order of trust: ADR-0008 puts P6 first; the working rules put "a P6 reading by the maintainer" first and the official text before Oracle help; the draft put the maintainer's decision first. | ADR-0008 (EVD-02). A maintainer's P6 reading is P6 evidence; a maintainer's decision settles an open question (EVD-06), it is not evidence of a value. |
| D3 | Oracle kinds: the stabilisation plan adds `hand` and `differential` to `p6`, `mpxj`, `standard`, `property` and `characterization`. | `tests/conftest.py` accepts the seven (EVD-01); `differential` is no evidence for a value (EVD-02). |
| D4 | Bandit: the working rules run it unpinned; CONTRIBUTING.md and `tests.yml:audit` pin 1.9.4. | Pinned (SUP-03). |
| D5 | vulture: the draft listed it as "adopted, when the app is rewritten"; `tests.yml:lint` runs it. | Enforced (COD-04). |
| D6 | SHA pinning: SECURITY.md says all Actions are pinned by SHA; the guard once read `tests.yml` only. | DEL-05 covers every workflow (settled). |

## 11. Adopted, not enforced

Decided, with their source; each row moves to its section, with its guard, once the guard lands.
The planned guard names the item of the remediation queue that brings it.

| ID | Rule | Source | Applies to | Planned guard |
|---|---|---|---|---|
| ADP-01 | Data of a closed or idle session is kept no longer than needed; caches are bounded and hold nothing of a file process-wide. | ASVS 5.0.0 7.3.1, 7.3.2, 14.2.2, 14.2.7, 15.4.1; CWE-226, CWE-400, CWE-524, CWE-770 | app | ADR-0051 (closed tabs); ADR-0031 (a refused session, `tests/test_sign_in.py`); `tests/test_audit_edges_app.py::test_no_function_that_takes_an_argument_is_cached_for_the_whole_process` holds the process-wide caches |
| ADP-02 | Session management and authorization meet ASVS 5.0.0 V7 and V8 at level 2, each requirement with its test. | ASVS 5.0.0 V7, V8; ADR-0031 | app, `deploy/` | one test per requirement, listed against its ASVS id |
| ADP-03 | The web framework's security settings are set explicitly, not left to its defaults. | ASVS 5.0.0 V3, V13 | app configuration | a test that pins each setting |
| ADP-04 | File and request text is escaped in one place before it reaches Markdown or chart HTML. | ASVS 5.0.0 V1, V3; CWE-79 | `app/base/ui.py`, `viz/` | one escaping helper and a test over every sink; `tests/test_untrusted_text.py::test_no_page_draws_a_link_from_the_text_of_a_file` holds the pages as the demo series opens them |
| ADP-05 | Secret scanning of the whole history (gitleaks), workflow lint (zizmor), Dockerfile lint (hadolint), passive dynamic scan of the served stack (OWASP ZAP baseline). | ADR-0028 (extension); stabilisation plan 2026-12-09 | repository, `deploy/` | one CI step each |
| ADP-07 | Every test carries an oracle marker. | ADR-0008; stabilisation plan 2026-12-09 | `tests/` | `tests/test_oracle_marker_ceiling.py` already holds the count of unmarked tests, which only goes down; the row moves when it reaches zero |
| ADP-09 | No self-satisfied test: no expected value computed by the code under test, no `any`/`all` over a list that may be empty, no swallowed exception, no "does not crash" alone, no golden regenerated by the test, no threshold so wide that anything passes. | ADR-0008; test audit 2026-12-09 | `tests/` | a syntax check of `tests/` for these forms |
| ADP-12 | Least privilege, GitHub settings: publishing needs the protected environment and a tag only the admin role creates; squash only; unused features off. | section 7.3 | repository settings | a weekly read-only settings job; yearly Review of collaborators and apps |
| ADP-13 | Least privilege, containers: each service has its own uid, joins only the networks it dials and listens only where its client dials; bounded memory and PIDs. | section 7.3 | `deploy/compose.yaml` | an exact-membership network test; the reachability step of `tests.yml:deploy` |
| ADP-14 | Least privilege, identity: only the routes a browser flow uses are published; administration answers only the admin; no long-lived admin credential; every key has an end date. | section 7.3; ADR-0031 | `deploy/` | route tests in `tests/test_docker.py`; the tailnet policy's own tests; yearly Review |
| ADP-15 | Least privilege, app: a per-reader feature names its readers and fails closed; outputs are created 0600 in 0700 folders; off the loopback the app starts locked. | section 7.3 | app, CLI | tests in `tests/test_sign_in.py` and `tests/test_cli.py` |
| ADP-16 | Least privilege, host: root jobs are scheduled tasks and SSH stays off; data drops use a non-admin account; each secret is readable by its one reader; secrets renewed yearly. | section 7.3 | `docs/deploy.md`, host | tests on the deployment guide; yearly Review on the host |
| ADP-17 | Least privilege, tooling: tests and scripts start from a stripped environment; every build input is pinned by digest or hash; a gate runs the base branch's copy of its checker. | section 7.3 | `tests/`, `scripts/`, `Dockerfile*` | an isolation test with CI canaries; pin tests for each build input |
| ADP-18 | Documents ASVS level 2 asks for: authorization rules, data classification, log inventory, key and cryptographic inventory (all four in [security.md](security.md)), remediation time frames ([SECURITY.md](../SECURITY.md)), recovery objectives (RTO, RPO: not written, [open](rewrite-study.md)). | ASVS 5.0.0 V1–V16 documentation requirements; Regulation 2024/2690 annex 4, 12 | `docs/` | `tests/test_engineering_standards.py::test_the_documents_asvs_asks_for_are_linked_and_hold_their_section` holds the links; the recovery objectives remain |
| ADP-19 | Work and memory per session are bounded (checks per standard). | ASVS 5.0.0 V2, V5; CWE-400 | app, `xer/calendar/` | limit tests at the boundary (limit, limit + 1) |
| ADP-20 | Uploads stay in the session's memory; xerscope's own code writes none to disk. | SECURITY.md; ADR-0017 | app | a test that uploads a file and finds nothing new on disk |
