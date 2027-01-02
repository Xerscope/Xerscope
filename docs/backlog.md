# Backlog

What is known to be wrong, unproven or missing, in the order it is worth doing. One
line per item; the evidence is in the tests or the file named. Remove an item when it
is done, add one when a check or a recalculation disagrees with P6.

## Proof: get an oracle for what has none

- [ ] **More P6 Check Schedule reports on shareable files.** `tests/test_p6_checksched.py`
      holds one: a synthetic project checked by P6 Professional 26.8, its F9 export rebuilt
      with xerkit, every line and list of the report and the F9 log asserted. Report R1
      (docs/standards.md, Sources) settled P6-12, P6-13 and P6-15 to P6-17 and stays local
      (`tests/test_p6_witness.py`). Still a reading of Oracle's help only, because no report
      shows it yet: LOE in P6-01, an in-progress activity whose remaining early start is
      before the data date (P6-10a), the hours per day behind `x` on a calendar other than
      8 h, FF / SF links in P6-15, the constraint options of P6-16 / P6-17.
- [ ] **DECM**: a DECM output on one real file, for `decm.toml`. The v8.0 sheets are read
      (docs/standards.md, Sources); what they leave open or contradict is under
      "DECM conformance" below.
- [ ] **Weekly exports after F9**: `xerscope recalc --report` on them is the only check on
      progressed and resource-dependent work outside the synthetic corpus; each shape it
      lists with differences is a rule to settle, with the P6 dates as the answer.
- [ ] **Critical path test, a date that holds part of the delay.** A finish constraint on the
      delayed activity that holds 250 of the 600 wd passes and the note calls it "the whole delay"
      (the finish moves as many calendar days as the activity's own finish); held entirely, it
      fails. No source gives a threshold: PAM 200.1 §4.12 reads the proportion "assuming zero
      float", Oracle says a soft constraint "can distort float". To settle with the maintainer.
- [ ] **Critical path test, the project finish.** The finish is read on the activities nothing
      follows; P6 schedules from "the latest early finish date of the last activity" (Oracle,
      Backward pass). The two differ when the last activity has a start-to-start successor only:
      held-out H4-12 (P6 finish on A1290, 2026-08-04 10:00) and H2-04. Reading the latest early
      finish alone no longer fails a Mandatory Finish on the finish milestone.

## DECM conformance

Where the official sheet (index in docs/standards.md, Sources) contradicts the current
rule; none is fixed. The 06A205a and 06A209a sheets name no LOE exclusion, so LOE stays
in, as coded (the `source` strings in `decm.toml` still call it unsaid).

- [ ] **06A401a**: the sheet compares the constraint-method critical path with the
      contractor's critical path; the code runs the delay-injection test (`cpm.py`
      `critical_path_test`).
- [ ] **06A210a**: exemption for LOE whose only successors are end-item deliverables or
      contract completion; not modelled.
- [ ] **DCMA-08**: PAM 200.1 section 4.8 also asks for a baseline start "within the detail
      planning period or rolling wave"; weekly XERs carry no such period, so every baseline
      start qualifies. The baseline duration is converted with the activity's current calendar.
- Still open, the sheets do not settle them: 06A205a leads (negative lags); 06A506b, for a forecast
  finish only: block 6 reads "on or before", block 10 step 3 "before" (for a start, step 2 reads "on or before").

## CPM: measure the rules in P6 26.8

- [ ] **The 12 probes where P6 26.8 and 23.12.1 differed** (docs/cpm.md, "Which version of P6"): schedule them in
      26.8, each project with its own options. If the difference holds, the rule changes: 26.8 is the target.
- [ ] **The other probes**, by group of identical options, to replace the 15,882 values compared so far.

## CPM: where the engine still differs from P6 23.12

Measured by `tests/test_p6_heldout.py` (`xerscope crosscheck --p6`): 54,726 values, 99.9 %
identical (12 differ).

- [ ] **Inferred day of 17 to 23 h**: a calendar without a work week gets one period from 08:00 of `day_hr_cnt`
      hours, cut at midnight, so 17 to 23 h/day give 16 h. No source says how P6 lays such a day out.
- [ ] **The 12 values that differ** are named in `KNOWN_DIFFERENCES` of `tests/test_p6_heldout.py`. 8 are on
      resource-dependent work (`cpm.py rsrc_early`, `place_late`, `analysis/schedule/resource_placement.py`; H27, H29
      and H30: 7 total floats, 1 early start). 4 are on two activities of task-dependent work: H6-07 A1010
      (early start) and H28-12 A1230 (work waiting for its resume date, with an expected finish: one witness).
      The deciding factor is not found.
- [ ] **Expected finish that leaves no working time** (`cpm.py
      set_aside_ignored_expected_finish`): work with a resource assignment ignores it, on the
      written account of the corpus author (cpp-cpm-engine changelog v2.9.53, commit 3646369:
      P6 23.12.1 measurements, rows not published). No held-out or probe row tells the two
      readings apart. To measure: one assigned and one unassigned activity, each with an
      expected finish before the data date, under P6 23.12 (confirms the rule) and under 26.8
      (unassigned work there follows the project exports); the free float of the assigned one,
      and whether a Finish On or a Mandatory Finish then applies, as xerscope reads it.
- [ ] **Critical path test, shortening of resource-dependent work** (`cpm.py _given_up_hr`): work
      sized by its assignments is counted as giving up remaining duration only when an expected
      finish sets it in both the plain and the delayed schedule. Once the delayed one no longer
      applies the date, nothing is counted: the stored remaining is not what such work lasts.
- [ ] **Start constraint on resource-dependent work under P6 26.8** (`cpm.py
      resource_pin_finish`): the rule is observed on P6 23.12.1 and applied to every version;
      26.8 is not measured. Smallest reading: the probe ZZ-CPP-QE4 after F9 in 26.8, where R's
      late finish is 14:00 with the rule and 15:00 if the constraint only bounded the late start.
- [ ] **SS / SF lag out of suspended work, shapes not measured** (`cpm.py lag_with_suspension`):
      under Actual Dates, into a level of effort, and on the lag of an assignment without a rate
      (`cpm.py assignment_of`), the suspension still counts as elapsed. P6 26.8 is measured on no
      shape of this rule. A P6 schedule of each, with the early dates that follow the lag, would
      settle them.
- [ ] **SS lead out of held work under Actual Start or Actual Dates** (`cpm.py start_link`): xerscope takes the
      lead from the actual start, so the successor can start before the predecessor's remaining work. Corpus
      H7-03 A1070 agrees for a successor already started, under Actual Start. No P6 row holds one not started,
      or Actual Dates. Smallest reading: P started, its remaining work held after the data date by an
      unfinished FS predecessor, P -SS -8 h-> S not started; after F9 with each of the two settings, the early
      start of S is the data date (xerscope) or the remaining start of P.
- [ ] **SF out of work under way under Progress Override** (`cpm.py pred_bounds`): read on one probe activity of
      P6 23.12.1 (ZZ-CPP-SPLO S5). The same pair after F9 in 26.8 would confirm it.
- [ ] **Delay by code, early start behind an SS or SF out of work under way** (`delay_by_code.py _with_leads`):
      the lead replayed lays at most the lag not yet elapsed, so the gain is read as duration, or under the value
      of an activity that follows (docs/formulas.md 5.4). Taking the lead from a milestone at the remaining start
      does not do: what follows the activity led is then no longer held by its remaining work, or by its open
      predecessor, and is charged a delay it does not have. It needs another way to put an early start back
      (ADR-0033); no P6 reading is involved.
- [ ] **Longest path when As Late As Possible work ends last** (`cpm.py longest_path`): it starts from the finish
      before the slides, and on corpus H10-10 it is empty. A P6 schedule of such a project, its Longest Path
      filter read, would settle it.
- [ ] **Total float under FT_Start, FT_Total and FT_Min**: 7 activities have P6's four dates
      and another total float. All 7 are resource-dependent, under FT_Start (H27-04 A1220, H29-03
      A1470, H29-04 A1440, H29-05 A1560, H30-05 A1550) and FT_Total (H30-06 A1450, H30-07
      A1580). `tests/test_p6_heldout.py`
      requires the agreement under FT_FF and FT_SS only.
- [ ] **Rules observed, not explained** (`cpm.py expected_finish`, `successor_limits`,
      `late_bounds`, `floats`): each agrees with the corpus and no Oracle page states it.
      Started work under Progress Override with an FF/SF predecessor keeps its remaining
      duration when the expected finish is earlier; the free float of started work under
      Progress Override runs past its start-type links and finished successors (H2-05 A1030;
      the former counter-examples H4-08 A1010, H12-07 A1120, H17-04 A1040 now agree); no free
      float on unstarted work under a primary Mandatory Start or Finish (508 of 508) nor where
      an expected finish is in force (707 of 707); with an expected finish in force a
      Mandatory Finish no longer pins unstarted work, the late finish is the lesser of the
      successors' bound and the date (H25-05 A1150); the project's late finish caps a pinned
      date (H12-09 A1330). P6 Professional 26.8 is measured on none of them.
- [ ] The corpus is synthetic, one generator, scheduled by 23.12: shapes it never draws
      are untested. No public P6 Professional 24 export exists; 23.12 and 25.12 bracket it.
- [ ] Sub-minute durations and lags: `TimeAxis.at` rounds half minutes to even, so 7.5 min
      lands on 7 or 8 depending on the axis anchor (other activities' dates), and the two passes
      can round apart (negative float on an unconstrained network). The corpus draws whole
      hours; how P6 rounds below the minute is undocumented.

## Checks and earned value

- [ ] Anonymised copy: costs are written 0, so DCMA-10 reads a task loaded by cost alone as not loaded. Either
      write 1 in place of a non-zero cost, or keep the exception (maintainer).
- [ ] **Assignment actual and remaining cost of a P6 XML export** (`xer/pmxml.py`, `_assignment_rows`): not read
      (`PlannedCost` is), so DCMA-10 scored on a schedule read from XML takes a task whose assignments carry an
      actual or a remaining cost alone as not loaded. The fields of the export are to be read in a real file
      before mapping them.
- [ ] **Total float of a P6 XML baseline** (`xer/pmxml.py`, `_task_row`): not read, so the Earned Schedule
      min-max gives no ESmin against a baseline read from a P6 XML export (docs/formulas.md 3.1). The field
      of the export is to be read in a real file before mapping it.
- [ ] **P6 Check Schedule readings a real report has not settled** (evidence so far: the
      P6 Professional 24 help 101248, report R1 and the P6 Professional 26.8 report of
      `tests/test_p6_checksched.py` (docs/standards.md, Sources), and one P6 Professional
      r22.12 report analysed by Ten Six, https://tensix.com/using-the-p6-check-schedule-tool/;
      the standard targets P6 Professional 24):
      - P6-02 / P6-03 count the secondary constraint (`cstr_type2`); the help is silent.
      - P6-11: 101248 counts an expense as cost loading; Ten Six writes that fixed-price
        (lump sum) costs do not register. The help is followed.
      - P6-13: R1 and the 26.8 report divide by every baseline activity, which xerscope
        follows, but both measure a project that is its own baseline. In the r22.12 report,
        with a separate baseline, P6 Professional showed BEI 6 / 6 = 1.0 where 11 activities
        were due (P6 EPPM gave 0.55 on the same schedule): a figure that fits neither reading.
        A 26.8 report on a project with a separate baseline assigned settles it.

- [ ] **Earned value against Oracle P6** (pages under docs.oracle.com/cd/F88968_01/client_help/en_US/):
      - PV: Labor Units: per activity (P6 Professional 26 glossary); Cost: per assignment
        (P6 Professional 26 glossary), implemented for the cost SPI (`planned_value_cost`).
        The date difference of that formula is taken in working time (assumed, unverified);
        `PV_COST_WORKING_TIME` switches to calendar time if a P6 Professional report contradicts it.
      - Manual future-period buckets are not modelled.
      - Schedule % Complete: which finish? The P6 Professional 26 help (G57535-02, glossary)
        gives two. Planned Value Labor Units: "how much of the activity's baseline duration has
        been completed" (baseline finish). Planned Value Cost, activity without resources:
        "(Data date - Baseline Start) / (Planned Finish - Baseline Start)" (current planned
        finish). `schedule_pct` and the activity part of `planned_value_cost` use the baseline
        finish (`ev_finish`). To settle: a P6 Activities export with "Planned Value Labor Units",
        BL start / finish and Planned Finish, on an update whose Planned Finish has moved from
        the baseline finish (no resource curve, data date inside both spans), compared with
        `xerscope pv-compare UPDATE.xer --baseline BL.xer --p6 export.csv` (a separate
        baseline file: with `--planned-baseline` the two finishes are the same date).
      - BAC, PV and EV cost are modelled (cost SPI); Actual Cost, CPI (cost) and EAC (cost) are
        not: AC, CPI and EAC stay in labour hours.
      - Cost uses the budgeted values (`target_cost`) whatever the EV basis.
      - Resource curves are not modelled: as an EV technique they fall back to activity %
        complete and are listed (`EvPoint.not_modelled`); on an assignment they are listed for
        PV cost (`EvPoint.not_modelled_cost`) and only counted for PV labour units (Debug
        block 9, `evm.pv_labor_check`).
      - The ETC technique "PF x (BAC - EV)" is not applied (EAC = AC + remaining); the technique
        of each WBS is read and reported (Debug block 8, warning on the Earned value page).
      - 0/100 and 50/50 with a non-physical % complete are untested.
      - The quote for the EV-basis Admin Preference ("When calculating earned value from a
        baseline use") is unverified.
- [ ] **Hours per day of the `_d` columns**: `CALENDAR.day_hr_cnt` of the activity's
      calendar. P6 converts with the Admin Preferences hours per time period unless "Use
      assigned calendar to specify the number of work hours for each time period" is set
      (Oracle, Time Periods tab - Admin Preferences); the XER does not carry that setting.
- [ ] INT-08 compares clock times. Across calendars P6 writes an FF 0 successor finish at
      Mon 16:00 before its predecessor's Mon 17:00 (H20-12 A1170), the same working minute on
      the successor's calendar. The engine now gives P6's date there (`crosscheck --p6`), so
      INT-08 can list such a link as broken: compare on the lag calendar.

## Delay analysis

- [ ] **Slip by activity code** (`analysis/updates/delay_by_code.py`): codes only; a discipline kept in a user
      defined field needs the UDF value read per activity (`xer/model.py` counts them, no more).
- [ ] **Project complete before the status date**: the recalculated finish is the status date, not the last
      actual finish, so the half-step's slip holds the days between the two
      (`tests/test_delay_by_code.py`). What P6 shows is to be read before changing it.
- [ ] **Longest path float under a Mandatory Finish** (`forensics.longest_path_float_d`): the card reads 0.0
      while the activity before the pinned one is late, when its finish does not fall on the pinned date (a 40 h
      end activity pinned two days before its logic: the predecessor holds −16 h and is off the recalculated
      longest path). Whether P6 keeps that predecessor on its longest path is to be read in P6 before changing
      the number.
- [ ] **Mandatory Start on the last task** (`forensics.finish_case`): reads `last task`, moving freely, though its
      start is pinned. The wording needs the help page of that constraint.
- [ ] **Slip by activity code, number of recalculations**: about one per own delay of the longest chain; one sweep
      in network order would remove the growth.
- [ ] Not implemented: discipline to contract mapping, time impact analysis (MIP 3.7).
## Dalux exports

- [ ] **Titles and statuses read on no real export.** `dalux/columns.toml` marks three titles as provisional
      (Numéro, Statut, Créé le) and lists no status, so every item reads as of unknown status until
      the lists are filled. Settled by the header row and the status names of one export (`xerscope dalux FILE`).
- [ ] A cell that names several rooms is kept as written: Dalux's separator is not known.
- [ ] Links tried on no real pair of files: the names of the room and lot codes and the lot table are the
      user's to write (`xerscope dalux FILE --columns TOML --xer UPDATE.xer`).

## App

- [ ] Not reachable by AppTest: the upload path (`file_uploader`) and a WBS row selection
      (`on_select`); both are checked by hand before a release.
- [ ] Baseline file: an XER picked in the folder or named by `XERSCOPE_BASELINE` is read and
      hashed again on every rerun (`_disk_baseline_file`, the `parsed_snapshot` key); an upload and a P6
      XML file keep their digest. Noticeable above ~50 MB only.
- [ ] Memory per loaded file: a synthetic 43 MB export (97,121 activities) holds about
      0.65 GB parsed, plus its raw bytes in session state. This sets how many weeks fit under
      the host's memory cap (docs/deploy.md §7): drop the bytes once parsed.
- [ ] Baseline in each file: building the baseline from the file re-reads the whole export, cached per
      session; costly on ~40 MB files. It also needs the raw bytes kept in session state, which the
      item above would drop.
- [ ] Display rounding: Python rounds half to even, Streamlit tables half away from zero
      (2.5 h: 2 on a card, 3 in a table); the Gantt % has no decimals (99.6 % shows 100 %).
- [ ] Gantt "Ask", a model: none deployed (docs/deploy.md §10 holds the measurements:
      55 % understanding, a third of grounded summaries misusing a value, on a 4-core x86). What would change the measurement, in order: a per-request literal grammar
      (IDs, dates, floats as the only alternatives in a fixed sentence frame) with a role
      check; `ngram-simple` speculation and `-lm mmap+mlock` on llama-server; a fine-tuned
      Flan-T5-small on synthetic pairs under ONNX Runtime; or a GPU host on the tailnet. The
      measurement client has been removed: a new measurement needs one again.
- [ ] Parser: a tab inside a text value shifts the row's later fields (only fields beyond
      the %F width are warned of). None in the 407 XER files of `tests/reference`.
- [ ] Gantt column separators: a width is narrowed by dragging or the arrow keys only (**Fit names** widens,
      a double click resets), against WCAG 2.2 SC 2.5.7.
- [ ] Gantt links: in an update that can be scheduled, a relationship with no recalculated driving flag (a
      level of effort's) is dashed like one that does not drive; Trace Logic says it is not known.

## Deployment and CI

- [ ] Verify on the new host, at the first start: `TS_AUTH_ONCE` across a restart; the Docker
      Hub login step now conditioned on a job-level secret; the tailscale state in its
      named volume (`tailscale-state`) kept when the stack is recreated; the hardened sidecars
      (`cap_drop`, Caddy read-only) still start.
- [ ] Verify on the new host: the `xerscope-caddy` image starts with the capabilities of
      `deploy/compose.yaml` (user 65532, cap_drop ALL, no capability added), and requests in a loop
      from a PC end in 429.
- [ ] Caddy image: `deploy/caddy/Dockerfile` replaces golang.org/x/net by v0.64.0 (CVE-2026-78661,
      CVE-2026-97044; Caddy 2.11.9 pins v0.60.0). Drop the replace once a Caddy release requires the fixed
      version: a replace pins one version and would hold back a newer one.
- [ ] Tailscale image: `deploy/tailscale/Dockerfile` upgrades busybox and ssl_client over
      tailscale:v1.106.6 (CVE-2026-38754, CVE-2026-124747); drop a
      package once a Tailscale release ships its fix. No scan exception is kept: a finding with a
      fix that Alpine does not ship yet turns `deploy` red until it does.
- [ ] Verify on the new host: the two nodes start on `xerscope-tailscale` (v1.106.6)
      and keep their state; the package `xerscope-tailscale` is public like the two others
      (docs/deploy.md §2).
- [ ] Pillow is left out of the lockfile (`exclude-dependencies`, `pyproject.toml`): 13.0.0 carries
      CVE-2026-137940 without a fix. Drop the line once a fixed release is a week old, or before a page
      shows a picture (`tests/test_docker.py` refuses one until then).
- [ ] Tailscale, oauth2-proxy and Pocket ID are compiled here from their pinned release with Go 1.27.5
      and x/net v0.64.0 (CVE-2026-97044, -97048, -97049, -97050, -97053). Once a release carries both, go
      back to its own binary: delete `deploy/oauth2-proxy/` and `deploy/pocket-id/`, or the build
      stage of `deploy/tailscale/Dockerfile`. The same holds for the CI's Trivy (`.github/trivy/Dockerfile`).
- [ ] Pocket ID image: `deploy/pocket-id/Dockerfile` raises axios to 1.21.0 in the release's lock file
      (CVE-2026-139876; v2.19.3 locks 1.20.0). Drop the `sed` and its check once a release locks 1.21.0 or later.
- [ ] Pocket ID v3 (3.3.0 of 2026-12-20 locks axios 1.22.0): the admin's API moves under `/api/admin/`, settings
      are renamed, a cache folder is needed, and the way back to v2 is a restored backup. The routes that
      `deploy/Caddyfile.auth` closes and redacts are to be read again first. Best done before the new host's
      first start, which then has nothing to migrate.
- [ ] Verify on the new host: the packages `xerscope-oauth2-proxy` and `xerscope-pocket-id` are public, and
      the readers' accounts and passkeys work on `xerscope-pocket-id` (the same v2.19.3).
- [ ] Caddy image: `deploy/caddy/Dockerfile` upgrades busybox, ssl_client, libcrypto3 and libssl3 over the
      caddy:2.11.9 base (CVE-2026-140044, CVE-2026-38754, CVE-2026-124747, CVE-2026-107494,
      CVE-2026-124709); drop the line once
      Dependabot brings a rebuilt digest.
- [ ] Caddy image: `deploy/caddy/Dockerfile` replaces github.com/klauspost/compress by v1.20.2
      (CVE-2026-116591; Caddy 2.11.9 requires v1.20.1). Drop the replace and its check once a
      Caddy release requires v1.20.2 or later. github.com/go-jose/go-jose/v3 v3.0.5
      (CVE-2026-116587) has no fixed release: listed by the scan, not failing it; bump it once a
      fix is published and Trivy reports a fixed version.
- [ ] Trivy is built from `.github/trivy/Dockerfile` (release pinned by digest, Dependabot after a
      7-day cooldown, libcrypto3 and libssl3 upgraded over trivy:0.77.0 for CVE-2026-107494) and is
      scanned with itself daily (`scanner.yml`): a red run there means the image has a fixed
      HIGH/CRITICAL finding; bump Trivy then, without waiting for the cooldown, or add the Alpine
      fix to that Dockerfile. Drop the upgrade line once a Trivy release ships the fix.
- [ ] Verify on the new host: tailscaled on a read-only root (the CI job `deploy` checks it on
      GitHub's Docker only) and the memory caps applied (no
      `does not support memory limit` from `docker compose up`).
- [x] Password hash in bcrypt cost 10 and one login shared by every visitor: closed by
      ADR-0031 (one passkey account per reader, no password left).
- [x] Pocket ID accepted PKCE `plain` and slid its refresh tokens without an absolute end: our
      build refuses both (`deploy/pocket-id/Dockerfile`, ADR-0031). Upstream declined the option
      (pocket-id/pocket-id#1886, closed as not planned), so the patch is ours to read again at each
      release, v3 included (its discovery document still announces both).
- [x] A full sign-in with a virtual authenticator in CI: `.github/workflows/signed-in.yml`
      (`scripts/signed_in.py`), with the enrolment by login code, a reader who is not listed, the
      WebSocket's origin, the cookies, Sign out and the logs. Still not run: the 8 h end of the cookie.
- [ ] A copy of the session cookie of a session nobody signs out reads the app until it is idle 30 minutes, or 8 h (no
      idle limit for a copy the app never saw); after a sign-out typed as an address, a page a copy had already open
      lives by the same limits. Signing out ends every other use of the copy (ADR-0031, 7.4.1).
- [ ] The app answers TLS 1.2 as well as 1.3 to the hop from Caddy: Streamlit hands uvicorn no floor. Read again at each
      Streamlit release (ADR-0046, "The hops inside the stack").
- [ ] Verify on the new host: the session store starts, `sessions.sh`'s files are readable by it, and a sign-out ends the
      session (docs/deploy.md §7, "Adding the session store to an existing stack").
- [ ] A copy of Pocket ID's own cookie is good for its 15 minutes, and a session opened on Pocket ID without going to the
      app lives as long: Pocket ID v2 keeps no list of its access tokens (ADR-0031, 7.4.1). Read again with v3.
- [ ] Verify on the new host: the logs machine (docs/deploy.md §12, ADR-0045), its four checks. Until then ASVS
      16.4.3 is open.
- [ ] Verify on the new host, if on two machines (docs/deploy.md §13, ADR-0048): the checks of the real firewall, its rule
      turned off included, a first certificate through the real Funnel, and a line of each machine in the logs.
- [ ] Verify on the new host: the daily certificate check (docs/deploy.md §12): its first line, a mail from
      `xerscope-silence`, and how long Cert Spotter takes to show a renewed certificate (not measured).
- [ ] Nobody watches the logs machine itself, and whoever is root on the app's machine can write the check's daily "ok"
      (ADR-0046, "Watching the certificates").
- [ ] A compromised tailscaled gives Caddy the visitor's address it wants (the PROXY header): the rate limits and the
      addresses of the logs then say what it says (ADR-0046).
- [ ] No limit on simultaneous connections per address, on either public name: the limits count requests (ADR-0046).
- [ ] The 8 h end of the session cookie is not run in CI (`signed-in.yml` cannot wait that long).
- [ ] The published image carries an SBOM and provenance (`image.yml`, docs/deploy.md §7) but
      no signature: a keyless cosign step.

## Structure (only once the above is done, at constant output)

- [ ] Complexity hotspots still above 10 (`ruff check src --select C901`): `_code_items` 15
      (`analysis/ask/lexer.py`), `_parse_metric` 12 (`analysis/quality/standards.py`).
- [ ] Duplications: `set_index("task_code")` in 18 places where `Snapshot.by_code` could
      serve; three changelog row builders (`_change`, `assignment_change` inside
      `_assignment_changes`, `_relationship_change`).
- [ ] Hours turned into working days by hand where `xer/calendar.hours_to_days` exists: `changelog.py`
      (`_duration_changes`, `total_float_change_wd`), `rules.py` (the finish variance), `delay_by_code.py`,
      `forensics.py` (`longest_path_float_d`), `dcma/fourteen_point.py` (CPLI), `evm.py`, and the messages of
      `cpm.py`. The shared function rounds to 6 decimals and these round to 2 or not at all: one call may move
      a value, so each is switched with its golden values compared.
- [ ] Two pickers of an earlier update: Changelog (From, one update back) and the Gantt's logic explorer
      (Changes since, the previous update). One helper in `app/page/state.py` would hold the rule on a pick that is
      no longer before the update shown.
- [ ] Computations still inside `app/views` (changelog, health, ppc, gantt): pure
      functions per page would be testable without AppTest. One cache policy
      (`parsed_snapshot` and `memo`, both in session state).
- [ ] `cpm.py`: the status × link × lag × option cases are spread over four methods; a
      table read by both passes would make each cell a test.
- [ ] `tests/test_p6_heldout.py` is four of the suite's seven minutes: score the sets in
      parallel.
