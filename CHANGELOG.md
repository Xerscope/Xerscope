# Changelog

All notable changes to xerscope are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the versions
[Semantic Versioning](https://semver.org/spec/v2.0.0.html): from 1.0.0 on,
the public API (the CLI, the `xerscope` package, the standards TOML) changes in a way that breaks
its users only with a new major version.

For what the product does today, in plain words, read [What xerscope became in 2026](docs/whats-new.md).

A release is a git tag `vX.Y.Z` (`vX.Y.Z-rc.N` for a candidate) on `main`, cut by the maintainer after the version and date
below are filled in: `.github/workflows/image.yml` then publishes `ghcr.io/xerscope/xerscope:X.Y.Z`,
`xerscope-caddy:X.Y.Z`, `xerscope-tailscale:X.Y.Z`, `xerscope-oauth2-proxy:X.Y.Z` and
`xerscope-pocket-id:X.Y.Z` with their provenance (docs/deploy.md §7).

## [Unreleased]

### Added

- Export for Power BI: `fact_activity` and `fact_assignment` end with `activity_key`
  (`<snapshot_idx>|<task_code>`), the one column to relate them on. The other columns are unchanged.
- Changelog: expected finish, suspend and resume dates, external dates, remaining units, units per hour, lag,
  "drives dates" flag and resource calendar of an assignment, project calendar and planned start are compared: they
  move the finish. The counts of changes grow where these differ. A fall of the remaining units of started work is
  progress and has no row.
- Changelog and Delay analysis: a warning lists the tasks whose Task ID changed between the two updates, read as
  deleted and added.
- Audit and PPC & progress: a step of the population, picked in its table, opens the tasks it left in the Gantt.
- Gantt: **Add their sequence** draws the tasks linked to those shown and highlights them; **Back to …** returns to the
  page they came from, on the same standard, check or week.
- Baseline window: **Compare the baselines before choosing** measures the latest update on each earlier update,
  the baseline its own file holds and the separate file picked (each baseline of a P6 XML export): BAC, PV, EV, SPI,
  status date and finish of each plan, and the one P6 names. It chooses nothing.
- Milestone trend: the date of each milestone in the baseline and the working days it is from it; and, when the
  baseline was made again, the same against the plan in force before, so that the delay the new plan took in stays
  in sight.
- Earned value: who carries the variance. The SV shared out by WBS level 1 or by the values of a task code, the
  furthest behind first, with the lowest float of its late tasks and the one that misses the most hours.
- Earned value: P6's forecast finish beside the date the plan ends at the pace held so far, SPI(t), or SPI(t) since
  the baseline when it was made with work under way. The date at the plan's pace (PF(t) = 1) is given beside it.
  It needs one update and its baseline. The comparison, and the
  one beside the TSPI, read P6's finish of the tasks the pace measures (those with baseline hours); later work without
  them, or not in the baseline, is named apart.
- Earned value: a new baseline is marked on the index chart and told: hours, tasks added and removed, and the
  time gap of the update on the old plan and on the new one.
- Remote stack: the logs go to a second machine over TLS, kept 90 days, and repeated failed sign-ins send a mail
  (`deploy/logs/`, docs/deploy.md §12).
- Remote stack: it may run on two virtual machines, the firewall between them: the relay (Tailscale and Caddy), which the
  Internet reaches, and the services, with the exports, the accounts and the secrets. `compose.relay.yaml` and
  `compose.services.yaml`, chosen by `COMPOSE_FILE` in `.env`; `sh certs.sh relay` for the logs of the second
  (ADR-0048). One machine stays the default and changes nothing. CI starts the services alone and checks that they have
  no way out. `docs/deploy.md` §13 has the zones, the flows, the checks on the real host, the move and the way back.
- Remote stack: a daily check mails when a certificate is near its end or missing, when Certificate Transparency shows a
  certificate of a public name whose key the stack never held, and when the check could not look, and on the third day
  without an "ok", which also tells that the logs stopped arriving (`deploy/logs/certificates.py`, `silence.sh`, ADR-0046). **To do on an existing
  stack**: the two cron lines of docs/deploy.md §12.
- Earned value: how far each SPI can be trusted. The share of the hours on tasks that did not change, the range the SPI
  would have if the tasks added, deleted or given another budget were counted otherwise, and the list of these tasks.
  The SPI stays P6's.

- The baseline of an update, picked or found in the export, stays its own when the next update is read, with its
  contents: an export written again under the same name, or deleted, changes no closed week. An update exported again
  keeps its baseline. Kept for the session, as long as the update stays ticked.

- PPC & progress: what the baseline asks for in the next four weeks. The starts and finishes it dates in the 28 days
  after the status date, and those overdue, beside P6's dates in the update: how many the schedule gives, which come
  late, and the late finish with the least float to act on first.

### Changed

- A standard with a setting that means nothing is refused with a message: a slip or status period of 0 or less, a
  negative limit, window or tolerance, `value_max` without `op = "between"`. A company standard read before can be
  refused now.
- The `bei` rule of your own standard with `missing_baseline = "ignore"` (the template's CUS-12): a finished task
  without a baseline no longer counts as completed. The index can fall.
- The `invalid_dates` rule of your own standard with `denominator = "started"`: a forecast date counts only on a
  started task, so the count no longer holds tasks outside its base.
- DECM 06A204b: the first and last tasks are found by their baseline date, not the instant, so every task starting
  on the first day or finishing on the last is exempt. The count can fall.
- DCMA-13 CPLI without a Must Finish By: of several finish milestones ending last together, the one with the least
  margin to its baseline finish is measured (then the lowest Activity ID) instead of the highest Activity ID, and
  the note names them; the value can change. One of them without a baseline finish gives n/a.
- DCMA-13 CPLI without a Must Finish By: the note names the constraints of the finish milestone it measures, which
  are not read. The value is unchanged.
- DCMA-12 and 06A401a: n/a ("no open task to delay") instead of fail when only milestones and level of effort are
  left open. The check then leaves the score.
- DCMA-12 and 06A401a: when a finish date on the delayed activity absorbs part of the 600 wd, the note says how
  much instead of "the whole delay reached the finish", and Schedule health opens that activity in Trace Logic. The
  verdict is unchanged.
- DCMA-12 and 06A401a: when P6's project finish (the latest early finish) is later than the finish the test
  reads on the activities nothing follows, the note writes it too. The verdict is unchanged.
- The CSV files of Earned value, the list of what the baseline asks for on PPC & progress, and the files of a check
  that reads a baseline say in a `note` column which baseline they were read on and how it was found; all but those
  of a check also give the earned value basis.
- Site items and `xerscope dalux` say when an item was tied to a task by its room alone, and warn when the column
  file names no activity code for the lots.
- A tab whose connection is cut for more than 15 seconds starts a new session (120 before).
- A separate baseline XER of the folder is no longer read again at each click: pages with many downloads answer
  faster with a large baseline.
- Delay analysis: the help says that a delay absorbed every week can draw two flat lines, that the columns of the
  series are to be added up, and that the split between kinds of change depends on the order they are applied in.
- Earned value: the TSPI is told in Lipke's words (achievable, recovery may be possible) instead of "the date
  holds", with the calendar days by which P6's schedule ends after the planned finish; the help says it does not
  read the critical path.
- Earned value: Pace (all updates) and its forecast finish say how many of the weeks loaded they read. With a
  baseline picked for the latest update only, that can be one.
- Delay analysis: the slip by task code is computed faster on a large schedule; no figure changes.
- Remote stack, sessions (OWASP ASVS 5.0.0 7.4.1): oauth2-proxy keeps the sessions on the server, in a new service
  `sessions` (Valkey 9.2.2, in memory, TLS 1.3): signing out, with the button or by the address, ends every copy of the
  session cookie. Its pages other than the sign-in's answer 404, matched on the address as sent, and none gives the
  reader's name or ID token. Pocket ID's own session ends when it sends the reader to the app; oauth2-proxy's error page
  works under the Content-Security-Policy and names no version. **To do on an existing stack**: docs/deploy.md §7,
  "Adding the session store to an existing stack"; every reader signs in again.
- Remote stack: a one-time login code of Pocket ID has 12 characters whatever its duration; the release makes 6 for 15
  minutes or less (`deploy/pocket-id/Dockerfile`, ADR-0048).
- Remote stack: the logs reach the second machine in TLS 1.3 only. Copy `send.conf` and `receive.conf` again.
- Remote stack: to sign everybody out, `docker compose restart sessions xerscope`; the session store's restart alone
  leaves the pages already open.
- Remote stack: a visitor cannot keep a failed sign-in out of the alert mail with a long header or an encoded address, and
  caddy-auth's log holds no request header but the browser's name. The identity node also answers 404 to Pocket ID's
  sign-in from another device, which no reader uses.
- Remote stack: oauth2-proxy's log no longer gets the secret prefix from an address it refuses as a redirect.
- Remote stack: when a reader left in the middle of an answer of oauth2-proxy, Caddy's error log printed the secret
  prefix (the `X-Forwarded-Uri` header). It is masked.
- IT deployment guides (English and French): option C describes the stack as it is (passkeys, two nodes, five images,
  its mounts, backup and removal) instead of the shared password it replaced.
- Remote stack: the visitor's TLS session ends in Caddy, on both public names, no longer in tailscaled, which forwards
  the bytes unopened and holds no key of them (ADR-0046). Caddy speaks HTTP/1.1 and TLS 1.3 only, gives no session
  ticket and asks for P-384 certificate keys: a browser of before 2018-2020 no longer connects (docs/deploy.md §7). **To do on an existing stack**:
  two folders, `caddy-data/app` and `caddy-data/auth`, then delete tailscaled's old keys (docs/deploy.md §7, "Moving the
  end of TLS into Caddy").
- The messages of the sidebar and of the pages are one short sentence each, with what to do; a **Why** button gives the
  cause, the files and the figures concerned.
- Earned value: SPI (4 weeks) follows a renumbered task when **Link renumbered tasks by GUID** is on.
- Earned value: SPI (4 weeks) reads no baseline. Each update is true until the next one: a week is asked the work its
  opening update had left, at that update's own P6 dates, and earned what the next one reports. The figure is there
  whatever baseline is picked, in a section of its own with its weeks. On the demo it reads 0.70, 0.55 before.
- The Baseline window asks for the baseline instead of proposing one: nothing is chosen beforehand, and Done waits
  for the choice, and for the separate baseline file when that is the choice. It is asked again when other files
  are read, since the latest update is then another; the last choice is proposed, not ticked. The window
  says which baseline the latest update names in P6 and whether the update before it named the same one. In a P6
  XML export, the baseline is picked among those the file holds.
- Each update is read against its own baseline, the one in force at its status date. A baseline picked in the
  window (a separate file, a loaded update, none) applies to the latest update alone; an earlier update keeps the
  baseline its file names when it is at hand, and is left blank otherwise. Earned value no longer measures the
  whole series against the baseline of the first update, and its "P6 view" switch, now the only reading, is gone
  (ADR-0039). No change since the previous update is shown when the two are read on different plans.
- The report no longer says a check is "now failing", or fixed, when it was not evaluated in the other update, for
  want of a baseline.
- `compose.yaml` caps the app at 2 GB of memory, without swap, 256 processes and 272 MB of temporary files.
  `XERSCOPE_MEM_LIMIT` raises the memory for a long series of large exports.
- A custom standard whose `constraints` metric names no constraint type is refused with the reason, on load and on
  the Audit page; it used to check nothing and pass.
- DCMA-10 counts a task as loaded when its assignments or expenses carry units or cost, or the task holds units of
  its own beside them; an assignment or an expense at 0 no longer counts. In an anonymised copy, whose costs are 0, a
  task loaded by cost alone reads as not loaded. P6-11 is unchanged, as in P6.
- The DCMA 14-Point and DECM critical path tests (DCMA-12, 06A401a) share one recalculation per update instead of
  running it twice. No figure changes.

### Fixed

- PPC & progress: with "Link renumbered tasks by GUID", a task renumbered in the week is one row and earns its change in
  EV. A 100 h task going from 50 to 60 % under a new Activity ID earned 60 h, as if it started from nothing.
- Custom rule `bei`: `missing_baseline` written with `due_from = "baseline"`, which does not read it, is refused.
- Audit: picking `due_from = "baseline"` on a `bei` check that holds `missing_baseline` no longer stops the page.
- Custom rules `dangling` and `missing_logic` read a link to another project by its type at a dangling end.
- INT-07 and INT-08 reasons write every date to the minute.
- The result, summary and set tables of no check are empty tables, not an error.
- INT-08 and 06A204b no longer error on a file whose only activities are WBS summaries.
- A calendar that works through exceptions only, more than a week after each day off, is no longer refused as closed.
- A calendar with no working time up to April 2262 is reported as a date out of range, not laid out past that date.
- Baseline not found: the note no longer says the project id is not a number when the export only lacks another version.
- Invalid dates: a check of actual dates only, or of forecasts only, no longer names the other side in its reason.
- A lag too long for the calendar is refused as a schedule that cannot be read, also on P6's stored dates.
- Late dates passed: an update without a data date gives no row instead of an error.
- Missed commitments: a series of one update gives no row instead of an error.
- Delay analysis and Gantt: the own delays, the longest path moves and the link types of a tied pair come in the same order from one run to the next.
- Critical path test (DCMA-12, 06A401a): fails when an expected finish on the longest path absorbs the delay and only a weekend makes up for it in calendar days.
- A calendar time past 24:00 (24:30) is read as 24:00; a period starting there could be read as ending before it starts.
- `changelog` prints a title line with its two files, their projects and data dates, and warns when the first file
  has the later data date: files given in the wrong order read as progress undone.
- `--show`, `sample --units` and `app --port` refuse a number out of range (usage error, exit code 2): `--show -1`
  dropped the last difference without a word, `--units 0` wrote the one-unit project and `--port 99999` ended in a
  traceback.
- `recalc` names the file on a logic loop and recalculates the files after it (exit code 2 as before). A table
  without a row is no longer said missing, `export` and `report` say that a file was given for the folder, `changelog`
  says `no change` instead of an empty table, and `--show 0` prints no empty table.
- `kill` or `docker stop` on `xerscope app` stops the server: the command did not hand the signal to Streamlit, which
  stayed up after it, and the image ran until it was killed. On Linux and macOS Streamlit now takes the place of the
  `xerscope` process, so its exit code is the command's and `Ctrl+C` prints no traceback.
- A reader that closes the pipe early (`check ... | head`) no longer ends a command with exit code 2 and no file:
  the files are written and the exit code is the command's own. A letter the output encoding lacks (cp1252 on
  Windows) is printed as an escape instead of the same exit code 2.
- `check --expect` no longer says `all counts match`, exit code 0, on a CSV that holds no count: it stops with exit
  code 2. It reads a CSV separated by semicolons or tabs, takes an id typed in another case or with spaces, and names
  an id that no check of the run bears (still a difference).
- `check --flagged` removes the list an earlier run left beside a check that now lists nothing or cannot run, and
  its help and the guides say what it writes: the items to correct, which for a minimum target are those that miss it.
- `crosscheck --cpm` says P6 settled six shapes it listed as open questions (FF / SF lag or an FF / SS / SF link from
  a finished activity, a lead from progressed work, free float under a lead or a mandatory constraint, a period edge
  on another calendar), each with its corpus witness, and describes the resource calendar case as `docs/cpm.md` does.
  What is excused is unchanged.
- `crosscheck --cpm` prints, for each file, how many differences a listed cause excused.
- `crosscheck --cpm` names the open activities MPXJ did not place and counts each as a difference (exit code 1): they
  were left out without a word.
- `crosscheck --cpm` names a file MPXJ cannot schedule, compares the files after it and writes `--out`: it stopped on
  the first one, naming no file. Exit code 2, or 1 when a difference no cause explains is found.
- `crosscheck` hands MPXJ the text xerscope decoded: a UTF-8 file with a byte order mark or a UTF-16 file ended on a
  Java traceback, and accented Activity IDs of a UTF-8 file read as disagreements. A file MPXJ cannot read gives one
  line naming it, with exit code 2.
- `crosscheck --p6` counts a case that cannot be scheduled as values that differ (it left them out of the share
  and could exit 0), and stops with exit code 2 on a case of `p6-results.csv` whose file is missing (it skipped it).
- A push to `main` waiting for its turn was cancelled when a third one arrived, and its commit never tested:
  each run outside pull requests now has a concurrency group of its own, and publications wait in a queue.
- The published Caddy and Tailscale images reused a cached `apk upgrade` that the scanned images ran afresh: they
  are now built without the cache.
- Three checks of the CI job `deploy` could not fail.
- `deploy/logs/certificates.py` is checked out with LF endings, so it starts on the host after a Windows checkout.
- `NOTICE` names the fonts the app ships: Hanken Grotesk, IBM Plex Mono and IBM Plex Sans.
- Checks of the repository that let a change through: the `move-only` job (order of statements, exchanged
  definitions, aliases, files that are not Python), the fitness and `FLOORS` ratchets (a measure taken out of the
  baseline, a second binding of `FLOORS`), the clone, mutation, Gantt browser and code map scripts.
- The packaged standards are read once per process, not on every rerun of every page.
- DECM 06A506a: the note counts a flagged task with no actual start, outside the base; alone it read "nothing to
  check". Counts unchanged.
- The custom standard template says dangling logic is the test of P6-16 / P6-17 on your own population, not a
  check P6 Professional lacks, and that built-in checks take parameters.
- Score of your own standard: an `item` named like another check's id no longer merges the two criteria.
- All checks, all updates: an update on which every check is n/a keeps its column, empty.
- The title above a check's list names what it lists: assignments (INT-03), pairs (P6-15) and, for a relationship
  type rule of your own, the links it lists.
- The float rule of your own standard says how many tasks have no total float, as P6-06 and P6-14 do; counts
  unchanged.
- The sentences under a check of your own standard say every setting that changes what is counted: tolerance,
  expenses, external links, dangling ends, started constraints, the dates read and, for P6-16 and P6-17, the
  dialog's Ignore options.
- A standard's target or parameter is written with all its digits, in the label, the settings sentences and the
  [[metric]] block of the Audit page: 1,000,000 read "<= 1e+06", which does not load, and long decimals were cut.
  The block escapes U+007F.
- A standard file that cannot be read is refused with its name: not UTF-8, or an integer of thousands of
  digits. An integer beyond 64 bits is refused on load; it used to stop the pages that list the standards.
- DCMA-04 and P6-07: tied relationship types are listed in the order FS, SS, FF, SF in the note, not in the
  file's row order.
- Audit: a line above the calculation sheet gives the settings in use, the sheet being written for those shipped;
  the descriptions of P6-04, P6-05 and P6-06 read "greater than x hours (limit_hours)" instead of 352 hours.
- The method texts and sheets quote P6's report and log lines in P6's words (Activities, Data Date), where
  "tasks" and "status date" stood inside the quotation marks.
- P6-16: the shown method no longer says a predecessor in another project is not read; one whose project is in
  the file is. The result was already so.
- P6-05, P6-07, P6-08 and P6-09: the note counts the activities with a successor in another project, a link
  left out without a word, and the sources no longer say Oracle's help is silent on external links: P6 EPPM says
  that a subset of them is checked. No count moves.
- DECM 06A506b is named "Forecast dates on or before the status date", the comparison it makes, and 06A504a/b
  describe the update one status period earlier, not the previous one.
- DECM 06A211a: the note counts the tasks without a total float, as DCMA-06 does.
- DECM 06A212a: the note counts the flagged links with no working time between the two compared dates, which
  the sheet's clock comparison flags. No count moves.
- DECM 06A205a, 06A210a and 06A212a: the note gives the links to and from other projects they leave out, and
  06A212a's funnel shows a predecessor in another project as such, not as one not complete. No count moves.
- DECM 06A504a, 06A504b and 06A506c: the update a status period older is chosen by calendar day. Status dates at
  17:00 and 08:00 four weeks apart were compared with the update before, or with none.
- DECM 06A506c: a forecast start or finish before its status date is no longer counted as riding it (sheet block
  9.4), and started work rides only with an actual start on or before the earlier status date (10.4.a).
- DCMA-09, DCMA-11, P6-10a and the `invalid_dates` rule: the note counts the tasks left unjudged for want of a
  forecast date. They passed without a word; no count moves.
- DCMA-08: with a baseline that holds none of the open tasks the check is n/a instead of passing at 0 %, and the
  note counts the tasks without a baseline duration otherwise.
- DCMA-08 and the `duration` rule on the baseline duration: the baseline hours are converted to days with the
  activity's calendar in the baseline, not its current one. A 50-day baseline task no longer passes the 44-day limit
  after a move to a calendar with longer days.
- Delay analysis: a change of the Must Finish By is counted at the constraints step, which applies it, not at
  calendars and options.
- Task history chart: a neighbour tied by two links is shown by the one that drives, not by the first in the file.
- Changelog: a WBS element given another code is one "WBS code changed" row; the activities under it are no longer
  listed as moved to another WBS.
- Changelog page: it no longer says it lists everything that changed; it names what is not compared (activity codes,
  user defined fields, WBS elements added, renamed or deleted, percent complete and duration types, planned dates,
  costs, expenses).
- Earned value anomalies: a negative BAC, PV, EV, AC or EAC is told, at the update it begins at.
- Earned value S-curve and monthly report: the forecast curve spreads the remaining hours of a started task from its
  Remaining Early Start, not from the data date.
- Earned value: each end of a week computes its earned value once instead of twice.
- Delay analysis: picking a second task code for the same pair of updates no longer searches the own delays again.
- Earned value page and formulas: Earned Schedule is said to be an extension of earned value, with where NDIA PASEG
  describes it.
- Index chart help: DCMA PAM 200.1 §3.1.2.1 gives 0.95 as the early warning for the cumulative SPI; the help no longer
  says no standard fixes it.
- SPI (4 weeks): its help no longer reads 0.80 as 80 % of the work asked being done; hours earned on work not asked
  count too.
- Task float charts and "Who carries the variance": the help says float is counted to a date to hold (the finish, the
  Must Finish By or a constraint), and that only a task on the longest path sets the finish. The glossary's "TF" and the
  Total float help of the Gantt and the logic graph say the same.
- Weekly and monthly reports: one "Float" alert names the open tasks (ten at most) off the longest path that miss an
  imposed date. Before, only the float of the longest path was read.
- Monthly report: the help of "Next lowest float" no longer says these tasks are the next that could set the finish;
  float runs to the nearest date to hold, and the next float path is not computed.
- Delay analysis and reports: a longest path that is unknown (no flag in the file, and it cannot be scheduled) is no
  longer compared as an empty one. No activity reads as left or entered and the stability is blank; both reports say
  the path is unknown.
- Site items and `xerscope dalux`: an export with more than 20,000,000 XML elements is refused as soon as the bound
  is passed; a list on a second sheet is said; up to 30 unknown statuses are named, then their number; a date format
  without a day, a month and a year is refused (every item was dated 1900); the column file no longer says that
  accents matter.
- Site items: an item the longest path alert could not be read on (no longest path, no status date) is counted as
  not judged; it was counted as judged without alert.
- Site items: "Forget", removing or replacing the export drops what was read from it; the CSV of every item is
  built on request.
- Anonymised Debug downloads: a cell that is exactly an Activity ID, WBS, project, resource, role or OBS code made
  without a letter refuses the file (database keys, settings and quantities aside); only codes holding a letter were
  searched for.
- Anonymised Power BI tables and other tables: the resource short name and WBS level 1 get their new codes and the
  earned value technique code is kept; the three columns were emptied.
- Reading a file: an infinite calendar `week_hr_cnt` stopped the load on a traceback and an infinite `day_hr_cnt` made
  every float 0 days; both now take the default, with a note. A calendar with no working time for more than 7300 days
  on end, and a WBS deeper than 500 levels, are refused by name (the pages showed an exception; the load time grew with
  the square of the depth).
- Reading a file: a file that starts with a UTF-8 byte order mark and holds a bad byte is read as UTF-8, with a
  warning, its accents and P6 version kept (the version decides an expected finish rule of the recalculation).
- Reading a file: a date cell that names no day ("2080", "2026-03") reads as blank and is named. A repeated role is
  reported and its first row kept, where the load stopped on a library error. The warning on a row too long says which
  row, and that its values may be one column late.
- Reading a file: warnings for a `.xer` without any `SCHEDOPTIONS` table, and for a project whose critical activities
  are the Longest Path when no activity carries the flag.
- P6 XML baselines: a `DOCTYPE` is refused; an end tag written with a blank no longer hides activities or baselines
  from the list; a `PercentCompleteType` with no XER code ("Scope") is named.
- App: a colon in a name of the file no longer turns into an emoji, an icon or a colour. Debug page: a very long date
  cell of a P6 CSV export no longer stalls the comparison.

- Ask: thousands set apart by a space are one number ("1 000 h" was read as 1 day). "milestones and LOE" lists
  both. A word that is the code of one branch or value and the name of another offers two readings. 29 February
  without a year is read; a date of December 9999 or with a number of many digits is left unread instead of stopping
  the page; past 30 nested parentheses the page says the sentence cannot be read.
- `xerscope lexicon` names a table or a key it does not know, a column that gives no words and a refusal that cannot apply,
  counts the groups read within one column, and names a file nested too deeply instead of failing.
- Reports: a move or a float over 0.005 and under 0.05 working day is written with two decimals, not as "no move" or
  "0" beside its alert; "a date set is missed" is printed only under a negative float; no "Every commitment was kept"
  when nothing was committed; the S-curve keeps its height, so its end labels no longer overprint.
- Earned Schedule: two paces written alike are "the same"; a pace needed is never written on the other side of the
  bound its words follow. Several "How to read" texts describe what is shown.
- The comparison of assignment dates with those P6 stored is computed once per file and faster; Health and Debug
  each computed it. No value changes.
- CPM: a schedule with many As Late As Possible resource-dependent activities is recalculated faster; the time grew
  with activities x assignments. No value changes.
- CPM: the warning on constrained work under way said the late dates apply mandatory constraints and that no
  reference file covers the case; it now says what is applied.
- CPM: a recalculation under Actual Dates with started work warns that no P6 output covers that option.
- `crosscheck --cpm` names a lag still running between two finished activities as an open case: MPXJ takes it back
  from the late dates, xerscope does not, and no P6 output settles it.
- CPM: an As Late As Possible task with work left, moved onto a start-to-finish bound, starts on the next opening (13:00, Monday
  08:00), as in P6, not on the close.
- CPM: As Late As Possible resource work whose slide keeps the same finish now takes the later start, as P6 does.
- CPM: under the float types FT_Start and FT_Total (imported files only), As Late As Possible resource work
  stretched to its start bound shows the start float run from that bound, as P6 does, not the finish float.
- CPM: when an SS / SF successor's bound gives the same working time as the late finish an FS or FF successor sets,
  the late start of task-dependent work is the next opening (13:00, Monday 08:00), as in P6, not the close. A float
  moves where a predecessor works through the break.
- CPM: task-dependent work with an expected finish behind an FF / SF link is sized from the expected finish before the
  link moves it, where it has an FS / SS predecessor and the link does not already hold its start; without one it
  keeps its remaining duration when the expected finish falls before the early start.
- Deployment documents, made true to the stack and the app. The five image packages are private: a host runs
  `docker login ghcr.io` (docs/deploy.md §2). `gh attestation verify` names the repository and the signer workflow. A
  new URL prefix needs the new callback URL in Pocket ID. The order of the installation is §4, §5, §3, §6. A final
  release moves `latest`, a candidate does not. A leaked ACME account key: deactivate the account before deleting the
  key. The node keys do not expire; a test for the tailnet policy is given. The IT guides list the app's environment
  variables, the Dalux export, the memory caps of option B and the time to fix of SECURITY.md.
- Delay analysis and Changelog: a remaining duration decreased while the Physical % complete did not move is a
  revision of the durations, no longer progress, and has its "remaining duration cut" row. A cut with no progress
  reported was credited to progress. Level of effort and the Duration and Units % complete types are unchanged. On the
  demo's last week, progress reads -7 wd and replanning +5 wd, where -2 and 0 were shown.
- PPC & progress: a start forecast at a status date is committed for the week that begins there, not for the one
  that ends there, where it had no working time and read as missed. A start at W−1's status date is therefore the
  week's, with "Include commitments late at W−1" cleared too. Finishes are unchanged. On the demo's last week, PPC reads
  67 % instead of 50 %: one start falls on the status date.
- PPC & progress: TA and TMR take from an earlier plan the dates of the week, plus, with "Include commitments late
  at W−1", what it dated before that W−1 holds late. They counted everything it dated up to the week's end: work
  done weeks before raised TMR, and a task put off each week was "anticipated" every time. On the demo's last week, one
  update ahead, TA and TMR read 33 % and 0 % instead of 100 % and 57 % (with the change above).
- Earned value: on the "At Completion values" basis the confidence in the SPI and its range compare budgeted hours.
  They scaled at completion hours by the ratio of the budgets, giving hours no schedule holds; the sentence says which
  hours are read.
- The choices made on a page (updates compared, week, PPC target, filters, **Ask the schedule** sentence, toggles,
  column filters) are kept while other pages are read, until the files change; leaving a page by the menu dropped them.
  A change of files now also puts the **Update** list back on the latest update.
- Ask the schedule: a word read in the task names keeps the tasks whose ID or name holds it as a whole word,
  singular or regular plural (words of three letters or more, English and French), no longer as a part of another word:
  `test` leaves "Latest" out, `e2` leaves "E20" out, and `200` leaves "DN200" out. **Search** and the column filters are unchanged.
- App: a file of the folder that is a link to a file outside the allowed root (`XERSCOPE_FOLDER_ROOT`) is
  refused, with a message, as an update and as a baseline; it was listed and read (CWE-59). A link that stays under the
  root is followed. The command line reads the paths it is given, as before.
- Site items and `xerscope dalux`: the description of a Dalux item is no longer read; it can name people and nothing
  used it. A column file that maps it still loads.
- Site items and `xerscope dalux`: when two rooms share a name or a description and only one of them holds a task,
  the item is *to confirm* and raises no DX-01 nor DX-02; it was linked to that task.
- Anonymised XER extract: the units of measure, typed in P6, are written `Unit 1`, `Unit 2`; they left as typed.
- Anonymised XER extract: a baseline file is named by the status date and the project xerscope reads in it
  (`plan_start_date` when `last_recalc_date` is blank), not by its first `PROJECT` row.
- Gantt **Table view** and Earned value's table of indices by update: total float, remaining duration and the indices
  are numbers, so a number filter (`<=5`) keeps their rows and a sort reads 2, 9, 10. They were text: the filter kept
  no row. An exact half is now rounded as in the other tables (0.25 reads 0.3).
- App: a page run no longer adds an entry to Python's import path. The list grew at each interaction, for every
  session, until the app was restarted, and slowed the imports that followed.
- A download whose notes name a baseline file of a generic name (`export.xml`) is written with the name replaced,
  instead of refused.
- A baseline picked for a closed week comes back when you leave **Baseline in each file**: applying that mode used to
  replace it for the rest of the session. An anonymised download reads each baseline kept from one P6 XML export,
  not only the first.
- Whatever baseline is picked for the latest update, the sidebar and Earned value say which earlier updates rest on
  an uncertain baseline, and the Baseline window offers the choice for those that have several candidates.
- Baseline window: the table of the baseline in force for each update says what the pages read, for a fallback, a
  baseline kept from an earlier week and one that cannot be read.
- Overview and Gantt say when the baseline finds fewer than 90 % of the tasks, as the other pages that show the SPI
  do, and the Gantt when it is dated after the update; Overview no longer says that nothing crossed a threshold when
  the baseline gives no SPI.
- Gantt: the CPLI says "for review", with the reason, when the check does not judge it (baseline on the planned dates
  of the file); BEI and CPLI give the note of their check in their help.
- Schedule health says what gives the update shown a baseline, as Earned value does, instead of a picker the sidebar
  does not have; the caption of the scores on Overview says which baseline they read.
- Audit opens again on the standard and the check chosen when you come back from another page.
- Site items: each value typed in "Open for more than (days)" is the limit used; every second one used to be
  dropped.
- The entries of the menu and the tabs of a section show a ring when the keyboard reaches them.
- Baseline window: with a file picked in the folder and another uploaded, Done waits and says so; the uploaded one
  used to be ignored without a message.
- The sidebar no longer says that another baseline is used for earlier updates that have none: the fallback picked
  serves the latest update.
- A score computed on the Overview no longer goes back to "not computed yet" once the pages have filled the
  session's cache.
- An update chosen alone waits its turn like a series: several readers no longer parse an export each at the same
  time.
- A load replaced by another choice of files, or given up with nothing ticked, stops: it no longer goes on beside the
  next one or keeps it waiting.
- A file of the folder that cannot be opened, or a folder that cannot be listed, is said so in the Files window and
  the sidebar; it used to stop every page.
- Report: the texts typed for one project are not shown in the report of another loaded in the same session, where
  they printed, names included, even with Anonymous exports on.
- PPC: a committed milestone deleted since is no longer counted as missed under "Milestones committed"; the count
  leaves deleted ones out, as the PPC does for tasks.
- Gantt: the level of effort tasks a check sends are drawn although Hide LOE is on. The button of DECM 06A210a,
  which lists level of effort tasks only, opened a chart with none of them.
- Audit: a standard uploaded again under the same id is audited with its own settings. The form kept those of the
  first file, and drew an Audit result nobody had asked for.
- Earned value: actual hours that fall are told on an update read on a new baseline too; the actual hours do not
  depend on the baseline.
- Earned value: a task deleted during a week, or moved to another value of the task code picked, no longer changes
  the pace of that week: both ends count the same tasks.
- Earned value: the window of SPI (4 weeks), Pace (4 weeks) and its forecast finish counts calendar days. A status
  date at 00:00 after a series at 08:00 no longer adds a fifth week, or blanks the figures.
- Delay analysis, slip by task code: a delay on a task held by a finish-to-finish or start-to-finish relationship is
  charged to that task, no longer to its successor nor left out.
- Gantt and Trace Logic: when two tasks are tied twice, only the relationship that drives is drawn and said driving.
- Changelog: calendars are matched by name. A file exported from another P6 database no longer reads as a calendar
  change on every task, and a calendar change hidden by two exchanged ids is listed.
- Delay analysis: another project calendar is applied at the calendars step, where it left a residual; a residual is
  explained as an input no step carries, listed in the changelog or not.
- Delay analysis: when a constraint of the last task sets the finish, the page says so instead of saying that the
  finish moves freely.
- Delay analysis: work added on a new calendar is scheduled on it from the step that brings it; its days no longer
  show partly at the calendars step.
- Ask the schedule: a branch, a code or a resource whose name begins with a small word such as "Phase", "Lot",
  "Partie" or "A" is found ("critical phase 2"), and an Activity ID such as A-1000, written as in the file, keeps
  that task alone. "à 5 jours" is not the branch or code "A-5".
- Ask the schedule: a word gives the same tasks each time the app starts. A word found in the names in the singular
  and in the plural could give the tasks of one form only.
- Weekly and monthly reports: the line under the title says how the baseline of the SPI relates to the update
  (uncertain, chosen, fallback, planned dates, none...), for the latest update and for an earlier one whose SPI is
  shown on a doubtful plan. It gave a probable baseline the words of an exact one, and an anonymised report named
  none.
  An SPI card without a value says "no baseline" only when there is none.
- Earned value: SPI(t) and SV(t) of finished work stay at their value on the last actual finish (planned duration /
  actual duration, Lipke) instead of falling with every later update, and the weeks after completion no longer lower
  the pace. Work finished before its plan starts shows no SPI(t).
- DECM 06A504a and 06A504b (actual starts and finishes changed) divide by the tasks that had the date in the earlier
  update, those deleted since included, as the v8.0 sheets ask (block 10 step 1). They divided by those of both
  updates, so the percentage rises when tasks started or finished in between. The tasks listed as checked are those of
  the earlier update, as they were there: the population says so, and the note names that update and says how many of
  its tasks were deleted since. The checks read n/a when nothing was dated in the earlier update.
- Reader: a line break inside a value cut its row without a word. The lines passed over are now counted per table,
  and activities left without an Activity ID are said. No value changes.
- Reader: a date whose offset has no four digits (`08:00+05`, `08Z`) is read as blank with the time zone warning; it
  stopped the load with a Python error. P6 writes no offset.
- Working time: while a calendar's axis grew for one computation, another one at the same moment could read wrong
  hours. Each computation now reads one window.
- P6 XML: a baseline holding a character XML does not allow, which P6 can write, is read with a warning; it was
  refused, and the error said the file had changed.
- Reader: a scheduling option written in another case (lag calendar, float type, progressed work, critical path type,
  external relationships, open ends critical, lag from early start, expected finish, multiple longest paths) or a
  longest path flag written so is applied; each fell back to another reading without a word. An unknown value is said,
  except for external relationships, which it ignores as before.
- Reader: a constraint type or a resource type that is P6's but for its case reads as that code (its constraint was
  ignored, its hours lost), and an unknown one is said.
- Calendars: the exceptions of a calendar whose data holds no work week are kept, as documented and as MPXJ reads
  them; its holidays were worked by the recalculation. A malformed or out of range exception date in such a calendar
  is now refused, as beside a work week; the file loaded.
- Calendars: a work week inferred because the file holds no work periods is now said, by calendar.
- Reader: a relationship lag, a calendar's hours per day, the critical float threshold, Must Finish By or an expense
  cost that cannot be read (a decimal comma) was replaced without a word; it is now said, with the rows. No value
  changes.
- Gantt and Tasks grid: the rows work from the keyboard and are exposed as a tree grid (level, open state, selection).
  `Tab` reaches them; the arrows, `Home` and `End` move, open and close; `Enter` or `Space` does what a click does.
  Opening one branch and picking a row needed a mouse (WCAG 2.2 SC 2.1.1, 4.1.2). After a click on a name, the
  arrows move over the rows; after a click in the timeline, they scroll it as before.
- Gantt and Trace Logic: `Esc` closes a tooltip first (Trace Logic and the full screen stay open), and the pointer can
  move onto it. A tooltip up now changes once the pointer rests on another row or card: while the
  pointer keeps moving, it still shows the first one, and a click on it only closes it. The wheel over a tooltip
  does what it does without it (WCAG 2.2 SC 1.4.13).
- Trace Logic: four arrow buttons move the view half a screen. A mouse or a finger could only move it by dragging
  (WCAG 2.2 SC 2.5.7).
- Float history of a task: a point whose link does not drive is drawn open instead of faded. At 35 % opacity it was
  under 2:1 on the page (WCAG 2.2 SC 1.4.11).
- Gantt: every bar reads at 3:1 on the page in both themes (WCAG 2.2 SC 1.4.11): a 1 px frame round open and completed
  bars and milestones, the line of the update compared with at full strength, and a darker WBS summary. An open bar
  was at 1.7:1 on the light theme.
- Gantt: a choice made from the keyboard in **Rows**, **Scale** or **Relationships** keeps the focus on that list. It
  fell back to the page (WCAG 2.2 SC 3.2.2).
- Gantt and Tasks grid: **Find a task** keeps what is typed, and the match reached, when a task is picked or the
  relationships arrive; typed in while they are computed, it keeps the keyboard and the caret too (WCAG 2.2 SC 2.4.3).
- Gantt and Tasks grid: the keyboard stays in the chart when a task's sheet is closed (on the task's row), when a
  task is picked in it (on the name in the new sheet) and when `Esc` leaves the full screen (on **Full screen**).
- Gantt and Tasks grid: at 640 px and below, a phone or a screen zoomed to 400 %, every column stays readable (WCAG 2.2
  SC 1.4.10): the Gantt's **Float** and **Finish** stand under each name, the Tasks columns scroll sideways beside the
  names, which stay in place.
- Trace Logic: a relationship whose driving flag is not known (an update that cannot be scheduled, a level of effort's
  relationship) says so. It was written "not driving: another relationship sets the dates".
- An expected finish that leaves no working time after the remaining start no longer empties an
  activity that has a resource assignment: its remaining duration is kept. Source: a published
  written account of P6 23.12.1 measurements (cpp-cpm-engine changelog v2.9.53), rows not
  published; not a P6 reading of this project.
- DCMA-12 critical path test: an expected finish downstream that the delayed schedule no longer
  applies counts as absorbing the slip it had given, in place of passing unseen: pushed past it (on
  assigned work or in an export of P6 26 and later), or overtaken by a later FF / SF bound (with or
  without assignment, every version). Resource-dependent work is not concerned.
- User guides (English and French): corrected against the app. **Files** and **Baseline** are two windows, the command
  line has 13 commands, and the tables of options, downloads, Debug blocks and shortcuts are complete. A separate baseline
  file serves the latest update only.
- Ask the schedule: the list of a negated word says what it filters ("Without successor", not "With a successor").
- Ask the schedule: a sentence says when dates are left out because they leave no task, and only as few periods
  as needed are left out: "starting in March finishing in May" keeps March when nothing finishes in May.
- Ask the schedule: a sentence of many dates is answered in a second. Eight months in one sentence held the app for
  minutes, every reader's with it.
- Files window: Done waits, and says why, when no listed file can be read. It closed with nothing read.
- First screen: it says to upload the demo files; the folder `data/sample` it told you to read is not found.
  A server with locked data is not told to upload.
- Baseline window: the help of **When a file has no baseline** says that a file or an update picked there serves
  the latest update only.
- `xerscope lexicon` refuses a folder that does not exist; it answered "0 group(s), 0 word(s)".
- `report --layout` with an unknown name lists the names accepted, and says that a `.toml` file does not exist.
- `dalux` says that a file does not exist, or that a folder is not a file.
- `crosscheck` without its optional extra says the command that installs it, with exit code 2; it ended on a
  Python traceback with exit code 1, the code of a finding.
- `check --help` names the four built-in standards.
- Delay analysis: "How to read" of the chart of the steps gives the steps and the order of the table.
- Changelog: the help of **Category** says "Relationships", as the list does, not "Logic".
- A count of one task reads in the singular in Schedule health, in the captions of the Gantt and of Milestone
  trend, and in the titles of the Debug blocks: "1 task is not in the baseline", "Show the 1 task in the Gantt".
- Earned value: the plan days gained and elapsed of the weeks of the pace have a label. Export for Power BI: so
  have the WBS sort order and the calendar ID, and the two columns named "Type" no longer share that name. The
  files downloaded keep their column names.
- Tables: the line under them and their "How to read" say that selecting a row brings the button that opens the
  task in the Gantt.
- Tables that open a task in the Gantt: filtering one after selecting a row no longer stops the page.
- Debug: the blocks follow their numbers.
- Anonymised downloads keep the words xerscope and P6 write: the category, the change, the field, before, after
  and the unit in the changelog, the step and how the finish is held in Delay analysis, the category in the Gantt,
  the EV technique, the P6 codes of the Power BI tables. They came out empty. A name of the schedule is still emptied,
  even one that reads like one of these words, a number or a date.
- Anonymised downloads: a text that another program than P6 wrote in place of an activity type, a status or a
  constraint type no longer leaves in the tables.
- CI: a test that never ends is stopped after ten minutes and named, and the weekly mutation run has the time to finish.
- CI: the tests of `deploy/pki.sh` and `deploy/sessions.sh`, which need root, run as root; they were skipped on every
  run.
- Filtering or searching a table while one of its rows is selected no longer offers to open another task in the Gantt:
  the selection is dropped when the rows change. So is a step picked in a population table when the table changes
  (another check on Audit).
- An update whose reading process runs out of memory is read again by the app itself, or named among the files not
  read; it used to leave the series without a message. A file the app never reached is named with what brings it back:
  untick it and press Done, then tick it and press Done again.
- A file that cannot be read for lack of memory says so; its line among the files not read was the file name alone.
- Delay analysis: a resource-dependent task on plan no longer reads as late at the progress step and early at the
  durations step; the slip by task code follows.
- Recalculated dates and floats: an SS or SF lag out of work that was suspended no longer counts the suspension as
  elapsed. The successors start when P6 Professional 23.12.1 starts them, later than before, and their floats follow
  (P6 probes and held-out corpus; P6 26.8 not measured).
- Resource-dependent work under a Mandatory Start, a Start On or a Start On or Before has P6 Professional 23.12.1's
  late dates and total float again when its resources work other hours than the activity.
- DECM 06A505a, renamed "In progress, wrong actual dates", counts the activities in progress (% complete above 0 and
  below 100) without an actual start or with an actual finish, as the v8.0 sheet asks; finished work is no longer in
  the total.
- DECM 06A506c (riding the status date) counts every incomplete activity, level of effort and activities added since
  the earlier update included, as the v8.0 sheet asks.
- DCMA-13 CPLI with a Must Finish By date measures the total float, late finish minus finish, in working days of the
  project calendar, like the critical path length; a last activity on a 10 h or a seven-day calendar no longer changes
  the float counted.
- In a custom standard, `missing_logic` with `dangling = true` no longer reports a dangling end on an activity that
  has no link on that side, which an exemption had passed.
- A series with two updates on one day shows both, each with its hour, in the monthly report by code value, the health
  history, the changes by week, the task panel and the PPC charts; one used to overwrite or join the other, or fail the
  Schedule health page.
- The value printed beside a status, in the pages, the reports and `xerscope check`, shows as many decimals as it takes
  not to contradict it (a BEI of 0.9545 reads 0.955 against > 0.95; a PPC of 79.6 % is no longer "80 %, under the 80 %
  target").
- Command line: `check`, `recalc`, `changelog`, `export`, `report`, `pv-compare` and `dalux --xer` say on stderr what
  was repaired or left out when a file was read, as `info` does: a figure computed on a repaired file no longer comes
  without a word. `changelog` says when the two files bear two project codes.
- Command line: `report` with a weekly, management or delay layout refuses a folder that holds a file without a data
  date, instead of reading it as the latest update or ending on a traceback.
- `report`, and the PPC of the app, no longer end on an error when the latest update holds no activity, only WBS
  summaries: the commitments are listed as deleted.
- Command line: `recalc --out` and `check --flagged` refuse two files whose outputs would bear one name, such as
  `week.xer` of two folders: the first one's results were lost, or mixed with the second's.
- Anonymous outputs: a value of a task code has one code (`XV…`) in every CSV file and report of a session, instead of
  "Value 1", "Value 2" that named another value from one table or week to the next. `(no value)` is no longer numbered
  as if it were a value.
- Anonymous downloads are no longer refused because an activity or a value of the file reads as a word of P6
  ("Complete", "In progress", "Task"), or a short WBS code spells a part of "Activity", "WBS" or "Calendar".
- Report: past 40, the reasons typed for the changes of the month are printed too; they were dropped from the file.
- Monthly report: without a baseline for the update that opens the month, its SPI is a dash, no longer that of a later
  update written as the start of the month.
- Help of SPI (Overview, Earned value, the reports' progress table): SPI climbs back to 1.00 as a late project ends, so
  it no longer says so late. The help of Time gap no longer calls SV the same gap. The alert rule is unchanged.
- `pv-compare` refuses a `--column` header the export does not hold, instead of comparing another column, and reads one
  whatever its case; a `--tolerance` that is not a number of 0 or more and a `--p6-total` that is not a number are
  refused, instead of answering "0 activities in gap".
- Values check of a pull request: a line whose source is still `<source>`, or holds no letter or digit, justifies
  nothing.
- Values check of a pull request: a lower share in the mutation baseline needs its justification line, and a raised
  ceiling of the tests (readable code and its nesting limit, oracle marker, docstring debt and length, modules per
  folder) fails it.
- The image is published only once every page of its app has run inside it on the demo files; a build whose pages
  raised answered on its health address and passed.
- Deployment guides: the old Tailscale machine is removed from the admin console before the replacement node
  starts, else the new one is named with `-1` and the public address is lost until it is renamed.
- IT deployment guides: the flow matrix of option C lists the pull of the session store's image from Docker Hub.
- User guides: which baseline of a P6 XML export `check`, `report` and `pv-compare` read with `--baseline`.
- The critical path test (DCMA-12, 06A401a) no longer stops with an error, nor reads the finish too early, when the
  last activities are followed only by a WBS summary.
- A lead (negative SS or SF lag) out of work under way no longer starts its successor before the remaining work,
  where the lag is counted from the Early Start (SS), and for an SF link: P6 Professional 23.12.1 and MPXJ start it
  at the predecessor's remaining start. An SS lag from the Actual Start and Actual Dates are unchanged. In Delay by
  code, an early start behind such an SS link, or an early finish behind such an SF link, can now be read under
  another value (docs/formulas.md 5.4).
- An SF link out of work under way no longer follows the option "Calculate start-to-start lag from", and on
  resource-dependent work a link that holds the finish past the expected finish wins even when only non-working
  time separates them, as in P6 Professional 23.12.1.
- Under Progress Override, an SF link out of work under way bounds the finish of its successor again, from the
  data date plus the lag not yet elapsed, as P6 Professional 23.12.1 does.
- With start-to-start lag calculated from the Actual Start, two finished activities in a row no longer hand an
  earlier activity's date to what follows, as in P6 Professional 23.12.1.
- Resource-dependent work As Late As Possible no longer slides past a start-to-start successor when its stored
  duration is longer than the time its resources take.
- In projects that calculate multiple float paths up to a chosen activity, As Late As Possible work outside those
  paths shows no free float, as in P6 Professional 23.12.1.
- With "Make open-ended activities critical" and Retained Logic, work that precedes a finished activity without
  successor has the total float of P6 Professional 23.12.1: that activity counts as an open end.
- The dates and total float of a level of effort tied to work under way are those of P6 Professional 23.12.1:
  an FS successor already started counts from its actual start; under Progress Override a predecessor under way
  gives no late start.
- A level of effort behind a finished start milestone, or under way with "smallest float" under Progress
  Override, has the late start and total float of P6 Professional 23.12.1.
- The recalculated project finish is the latest early finish of the activities, As Late As Possible work
  included: Integrity and the delay pages no longer show a gap with P6 on a schedule whose dates all agree.
- Tasks page: between 641 px and about 815 px of window width the columns that do not fit beside the names are no
  longer cut off; the grid scrolls sideways under its names whenever it lacks room, as on a phone.
- Gantt: in **Find a task**, `Shift+Enter` on a text just typed goes to the last match, not the last but one.
- Gantt: **Find a task** keeps what is typed in it when a filter adds or removes a line above the chart (**Search**,
  a period, the driving tasks alone, a WBS branch): the chart was mounted anew, which also closed what the viewer had
  opened.
- Gantt: under **Figures**, the figures wrap onto as many lines as the panel's width asks; at 1440 px BEI was cut and
  CPLI out of sight.
- Gantt on a phone: the page's name no longer overlaps the context banner under it.
- Schedule health keeps the standard picked while another page is visited, as Audit does.
- Overview: when the baseline gives no SPI and nothing else is listed, **To look at** says that the SPI is not measured
  on this baseline and that no other figure crossed a threshold, instead of a heading with nothing under it.
- Anonymised downloads: a file named exactly after a one-word column (`new.xer` and the column `new` of the progress
  CSV of PPC & progress) no longer has the download refused for that column. A name found inside a longer column name
  (`start.xer` and `early_start_date`) or in a cell is still refused.
- App: a baseline file named by `XERSCOPE_BASELINE` that cannot be opened is said in the sidebar, by its name, instead
  of a traceback on every page; so is one that is not there, deleted during a session for example.
- App: on a locked server, the Baseline window no longer asks for an upload when no baseline file can be read.
- Anonymised downloads: a file replaced on disk by one that is no longer a schedule is named on the page, instead of a
  traceback.
- Earned value: with no task of the baseline in the update, the percentages of BAC show a dash, not "nan %".
- Ask the schedule: a company's lexicon group no longer hides the built-in translation of its words; both are offered,
  the company's first.
- Ask the schedule: branches of the same name are each offered, with as much of their path as tells them apart (ten
  names at most, then the WBS code). Under parents of the same name, only one of them could be picked.
- Ask the schedule: a sentence joining several names with "or" reads each part once, not once per reading beside it.
  On a schedule with many branches of one name, the page held several seconds at each click.
- Search, table filters and Ask the schedule: "oe" finds "œ" and the reverse ("gros oeuvre", "gros œuvre"); the same
  for æ, ø and ß.
- Ask the schedule: a WBS code is found as P6 shows it in its row ("ELE"), at any level, no longer only by its full
  path.
- Ask the schedule: "terminées en mars" and "done in March" read the finish date first, as "terminé en mars" does;
  they read the start.
- Ask the schedule: "sans aucun successeur", "hasn't started", "not yet started", "pas encore commencé" and "all but
  milestones" kept the opposite tasks.
- Ask the schedule: names written in Cyrillic, Greek, Chinese or another alphabet are read, and a single character
  left out is named ("level 3" says that 3 is ignored), except the small words a, c, d, l and y ("critical C"). A
  WBS code of one letter is read as "wbs B", or typed by itself.
- Ask the schedule: a date range is read whole, however it is written ("du 3 au 12 mars", "from 3 to 12 March", the
  label the page writes), and "depuis le", "no earlier than", "after the" are read as bounds. One day alone was kept.
- Changelog and Delay analysis: the Task ID change notice no longer says tasks are also paired by P6 `task_id`;
  these two pages pair by GUID only.
- PPC & progress: the Task ID change notice no longer pairs, by P6 `task_id`, two tasks whose GUIDs differ, nor
  adds a second pair to a task its GUID already pairs.
- Weekly and monthly reports: a milestone past its late date is one late start or one late finish, not both.
- Milestone trend: **Last update (wd)** is blank for a milestone that the update before the latest does not hold; it
  showed the move since an older update.
- PPC & progress: without a baseline, the hours earned in the week use the change of % complete as computed, not
  rounded to 0.01 point.
- PPC & progress: the look-ahead table reads each plan of a week once, for the same figures.
- Delay analysis: a commitment missed on the longest path can move the finish; the page said that it moves it.
- Milestone trend help: a red arrow is the drift since the first update, not this week's replanning; the conclusion
  now reads the last move.
- PPC & progress: the help and the user guide say the commitments are read on the schedule's forecast dates, so a
  site's own weekly work plan can give another PPC; "promised" reads "planned".
- PPC & progress: **Unplanned work** says that a task planned for later and done early is not listed there.
- Baseline warnings: a copy, held by the same export, of the baseline the updates name no longer warns that
  figures differ. An update measured on a loaded update says so, without naming an export. The renumbered-tasks
  warning names the check box as it reads.
- Files window: a file without a status date cannot be ticked; a header is read again when the file is replaced
  with the same size and modification time.
- A refused project pick is no longer said once a pick is applied. A project without a status date picked in the
  window is refused, where the page stopped with an error.
- Another series drops the anonymisers and the built downloads of the one before.
- A number filter reads `1,5` as one and a half, not 15; a yes/no column names `true, false`.
- File text is shown as written: signs such as `->` and `--`, HTML entities, a file name uploaded twice, a
  baseline id and the names the anonymised extract leaves out.
- The tooltip of the Constraint columns gives P6 Check Schedule's hard and soft constraints.
- Compare with a P6 Check Schedule report: a line of the CSV whose id is no check of the standard is named as not
  compared, where it was left out without a word; ids are read in any letter case.
- Schedule health: a second click on the selected standard keeps it; it showed DCMA 14-Point with no option selected.
- Debug: the Diagnostic section names the tables of its blocks that are not in the zip.
- Debug: a file that cannot be scheduled (a logic loop) shows its blocks and builds the diagnostic zip; only
  blocks 2 and 3 are replaced by the error. The page showed none.
- Debug: an update holding only WBS summary rows no longer stops the page on a TypeError.
- Milestone trend: the help of Finish milestones says it picks six at most; no critical milestone, and an Ask
  filter that keeps no task, are said; a milestone without any forecast date is no longer called complete.
- Tasks: under an Ask filter that keeps no task, the page no longer says that the update holds none.
- The help of Download changelog, of a check's Download list and of the two PPC downloads no longer says "as it is
  shown": the first two files hold the whole list, the PPC ones the tasks the filters keep, those that did not move
  included.
- Delay analysis and Report keep their title and context banner when the first update is picked.
- Earned value: the note under the Calculation no longer gives DCMA's BEI formula under a card that shows P6's BEI
  too; both formulas are in the card's help.
- Earned value: the lists of tasks whose EV technique or resource curve is not modelled give their count and end
  with "…" past twenty; they named the first twenty as if they were all.
- Delay analysis and the monthly report: the finish chart of the updates breaks at an update that could not be
  read, instead of joining its neighbours.
- Delay analysis: a finish that cannot be computed is a dash, without a change beside it, where "+nan wd" showed.
- Earned value: with no baseline task in the update, "No group is behind plan." is no longer written, and the
  confidence line gives no SPI value or range where P6's own count has no planned hours.
- Overview and Earned value: the change on a card reads "since the previous update", not "this week": the two updates
  can be a month apart.
- Trace Logic: the card of a deleted task or of another project takes the keyboard's focus, which shows its
  tooltip, and no longer says "Click: trace this task".
- PPC & progress: an Activity ID that holds HTML markup, named in the note of a week, shows as written in the chart's
  hover.
- Delay analysis: the hover of the finish chart writes "Finish before replanning" whole.
- Task history: a neighbour keeps one colour as predecessor and successor, and at most three are picked, so no
  line takes the colour of the task's start, finish or float.
- Gantt: the amber vertical line at the forecast finish is labelled Finish, with its date on hover, and the
  reading names it.
- Gantt: the Project scale frames the lines of the update compared with too; one ending after the project's finish
  or starting before its start was cut off.
- Gantt: on a narrow timeline the header keeps every year, short ("'27") where the year is narrow, and labels
  months at an even step from January; a year was dropped and the label before it covered two.
- Gantt and Trace Logic: five fields no script read are no longer sent to the browser.
- Debug: block 14 counts the Ask variants once it is opened, not while it is closed.
- Audit: choosing "between" no longer errors before anything is typed, the end of the band opening on the value;
  the target's help names the "== n" form it accepts.
- Gantt, Trace Logic and a task's history: % complete has one decimal, as every other percentage; 99.6 % complete no
  longer reads 100 %.

### Security

- A new file that the command line writes from a schedule (check, recalc, changelog, report, export, pv-compare,
  dalux, crosscheck) is readable by its owner only (0600), a new folder is 0700: under the usual umask every account
  of the machine could read them. **To do** to share one: `chmod`. To read from a Linux host what the image wrote
  into a mounted folder (it writes as uid 65532), as root: `sudo chown -R "$(id -u)" <file or folder>`.
- `xerscope app` with a `--host` other than this computer starts locked (no folder field, no upload, no Debug page)
  unless `XERSCOPE_DATA_LOCKED` is set. **To do** for a `docker run` of the image or a compose file of your own that
  publishes the port on the loopback and needs the folder field or uploads: set `XERSCOPE_DATA_LOCKED=false`, as the
  `compose.yaml` of the repository now does.
- The command line writes a control character of a file visibly (`\x1b`): a crafted name could erase or repaint what
  xerscope printed on a terminal (CWE-150).
- Remote stack: **My sessions** ends another session only within 5 minutes of a sign-in; later it asks you to sign
  in again with your passkey (OWASP ASVS 5.0.0 7.5.2).
- Remote stack: a session that is ended, idle, 8 h old or of a removed reader releases its series from memory, its
  page left open included: an open page looks at its sign-in every minute.
- Remote stack: **End all other sessions** and a reader's removal also end a sign-in ahead of the app's clock, and
  **My sessions** no longer lists sign-ins idle past the limit.
- An ID token that also names another application is refused.
- `XERSCOPE_DATA_LOCKED` locks with any value but empty, `0`, `false`, `no` or `off`: a mistyped value no longer
  unlocks.
- With `XERSCOPE_FOLDER_ROOT=/`, the folders under it are read.
- The upload field no longer says that nothing is written to disk: a file over 1 MB passes through a temporary
  file while it arrives.
- Publishing: the job names the environment `publish`, so that a reviewer set on it on GitHub approves each
  publication (docs/deploy.md §7); a version tag whose commit is not on `main` publishes nothing; a release image
  imports no build cache; the Docker Hub token reaches its login step alone.
- CI: every job declares its permissions and its cache access; the `values` and `moved-code` checks run the base
  branch's script.
- `.gitignore` covers the folders where an interrupted `pki.sh` or `certs.sh` leaves private keys.
- On a server with sign-in, the files and results of a closed tab are removed from memory 15 to 20 seconds after it
  closes, without waiting for another reader.
- A WBS name, a Task ID, a calendar name or a file name is shown as written on the Gantt, Changelog and Delay analysis
  pages: a link or an image written in a schedule is no longer drawn.
- Anonymised XER: a row shifted by a tab inside a name left the end of the name, as written, under a copied column.
  A copied column now takes only dates, numbers, Y/N and P6 codes; another value is emptied and its column listed.
  The anonymised copies of the reference files are unchanged.
- Anonymised XER: a P6 code written in another letter case ("tt_task"), which the reader takes, was emptied: the copy
  computed other dates than the original.
- A Dalux export under the upload limit could still take gigabytes (CWE-770): text written in the cells was not
  counted, and one sheet listed under many names was read once per name. All text now counts, numbers included and
  the XML's indentation apart, the bound goes from 200 to 50 million characters, and one sheet is converted at a
  time under the same bounds. Sheets after the one that holds the list are no longer read.
- A crafted calendar of hundreds of periods a day with one far date took gigabytes of memory when the file was
  scheduled (CWE-770). A file whose calendars hold more than 6,000,000 working periods over its dates is now refused,
  with the calendars named. The largest reference file holds 17,477.
- CSV: a formula after a `;`, a tab or a line break inside a text, or behind a control character, gets the apostrophe
  too: a spreadsheet that splits the file on `;` started a cell there (CWE-1236). The full-width signs count.
- Remote stack: our build of Pocket ID refuses PKCE `plain` and an authorization request without a challenge, and
  accepts no refresh token (ASVS 10.4.6, 10.4.8; ADR-0031); the public identity node answers 404 on
  `/api/oidc/token`. A client you added yourself to this Pocket ID must use PKCE S256 and cannot refresh.
  On the host: this and the next two entries are one update, in the order of docs/deploy.md §7, "Moving the end of TLS
  into Caddy" (if `XERSCOPE_POCKET_ID_IMAGE` pins a digest, change it to the new one first).
- Remote stack: a reader is named by the account's `sub`, never reassigned, not by their email (ASVS 10.5.2).
  **To update, add each reader's `sub` to `readers/emails.txt` before you replace `compose.yaml` and the images**,
  then delete the emails: the order is in `docs/deploy.md` §3. With emails only, nobody gets in.
- Remote stack: once a session has ended, the app refuses its HTTP requests too: static files, downloads
  (`/media/`) and uploads answered a copy of the sign-in cookie for up to 8 hours (ASVS 7.4.1).
  With a sign-in, `xerscope app` serves the app as a Streamlit `st.App`; without one, nothing changes. `starlette`,
  which Streamlit already installs, is now listed as a dependency.
- The app verifies the ID token of each request with Pocket ID's public keys: signature, issuer, application, and that the
  passkey was asked for at this sign-in. It trusted the headers of the proxy in front. **To update, copy `compose.yaml` and
  `issuer_keys.py` with the new image**: with the older one, every sign-in is refused. The new service `issuer-keys` stops by itself after each
  start. New dependency: PyJWT, with cryptography.
- One hour after the sign-in, a new tab, a reload or a connection cut and made again asks for the passkey: the ID token has
  expired. A page left open goes on, within 30 minutes idle and 8 hours.
- Text the app did not write is shown as written: a standard's names and descriptions, the browser's name in "My
  sessions", and file names, relationship types and Activity IDs in the charts could draw a link or an image, and an
  Activity ID holding `%{y}` changed the float chart's hover.
- An uploaded standard holds 64 checks at most, with bounded texts, and one is kept at a time. A report count that is
  not a whole number of zero or more is refused, naming the check: it stopped the page, or was compared as valid.
- One series is read at a time in the whole app: two readers' loads side by side could pass its memory cap and end
  every session.
- CI signs in with a passkey: the whole remote stack, a browser with a virtual authenticator, a reader who is listed
  and one who is not, the WebSocket's origin, the cookies, Sign out, the logs (`signed-in.yml`).
- `docs/security.md` says who may do what, what the data is, which keys exist and what to do when one leaks, what is
  logged, and the limits; `SECURITY.md` gives the time to fix a flaw.
- "Sign out" ends the sign-in in every open tab. The tabs kept working until 30 idle minutes or 8 hours.
- "End all other sessions" also ends those the page cannot list, and a reader removed from the readers file then
  put back does not get the earlier sessions back.
- A mistyped `XERSCOPE_SIGN_IN` shows no page, and so does a missing one behind the sign-in proxy. Both
  turned the app's own checks off without a word.
- Pocket ID sees each visitor's own address. It saw one for everybody: a visitor who failed enough passkeys slowed
  every reader's sign-in, and its audit log told no one apart. oauth2-proxy no longer logs an address the visitor chose.
- `xerscope app` on this computer and the container of `compose.yaml` open no session (the WebSocket a page runs on)
  under any other host name than localhost, 127.0.0.1 or ::1, so that a web page cannot drive the app by DNS rebinding.
  **To do** if you put a proxy in front or publish the port on the network: add the host name or the address your
  readers type to `STREAMLIT_SERVER_ALLOWED_HOSTS`, or their pages no longer connect. Your value replaces the three
  names: keep in it those still used. A `server.allowedHosts` list in `~/.streamlit/config.toml` no longer counts there:
  move its names to that variable (docs/it-deployment-guide.md).
- Reader: an `.xer` made of one very long %F line, or of thousands of repeated ones, is read in time linear in its
  length (CWE-407); a 0.2 MB file could hold the app for 11 s. What is read, warned about or refused does not change.
- An anonymous report refuses a title or a comment that names an activity by a numeric ID, or by an ID holding a
  digit or a name of several words written in another case, and says which words to change.
- Ask the schedule: a file holding a very long name no longer holds the page of the Ask field, its words are read in
  one pass.

## [1.0.0-rc.1] - not tagged yet

Release candidate of 1.0.0, and the first release to be tagged. The visual redesign still goes in before the tag.
From the tag on, the features are frozen: the candidate is audited, only fixes, security updates and
documentation go in, and the audit decides whether it becomes 1.0.0.

### Security

- A small file can no longer ask for gigabytes of memory. A Dalux export is counted before it is opened (every
  cell between the corners its sheets name, every shared text a cell shows): 1 kB could end the app's process,
  every session with it. An `.xer` whose short rows would be padded to more than 20 million cells is refused
  (400 kB asked for 7.5 GB). A Dalux column file has 20 date formats at most (2 000 took 30 s for 100 dates),
  and one nested too deep is refused with a message.
- Report page: a report built with the real names is no longer offered once "Anonymous exports" is switched on,
  nor a report built on another baseline: it must be built again.
- A Dalux export whose archive is damaged (bz2, LZMA) or in an encoding the reader does not know is refused
  with a message instead of an error page.
- Pocket ID image: axios 1.21.0 in its pages (CVE-2026-139876), 1.20.0 in the release. The list of packages the
  image shows is the one of the pages built here.
- Pillow is no longer installed: its latest release, 13.0.0, has a vulnerability without a fix (CVE-2026-137940).
  Streamlit requires it and imports it only to show a picture, which no page does.

- Remote stack, rules at the edge (OWASP ASVS 5.0.0): the sign-in redirect escapes the path asked (1.2.2); a
  sign-out another site starts is refused (3.5.3), the app's own clears cookies, storage and cache in the browser
  (14.3.1); the page's WebSocket opens from the page only (4.4.2); an upload is held to 2 MB and 30 in ten
  minutes, and Pocket ID takes no picture or logo (5.2.1). On the host: copy `deploy/Caddyfile` and
  `deploy/Caddyfile.auth`, then restart the two Caddys.

- Remote stack: Caddy, Tailscale, oauth2-proxy and Pocket ID run on Go 1.27.5 and golang.org/x/net
  0.64.0 (CVE-2026-97044, CVE-2026-97048, CVE-2026-97049, CVE-2026-97050, CVE-2026-97053), Caddy on
  klauspost/compress 1.20.2 (CVE-2026-116591). No release of the last three carries the fixes yet: their
  binaries are compiled here from the pinned release. Tailscale moves from v1.106.4 to v1.106.6;
  oauth2-proxy (v7.15.6) and Pocket ID (v2.19.3) keep their version and become two new packages,
  `ghcr.io/xerscope/xerscope-oauth2-proxy` and `ghcr.io/xerscope/xerscope-pocket-id`: on the host, make
  them public first (docs/deploy.md §2), then copy `deploy/compose.yaml` and recreate the stack (§7).
  The CI's Trivy is compiled the same way.

- App image: the distroless base moves to `cc-debian13:nonroot@sha256:14722696…`, which ships
  glibc 2.41-12+deb13u6 (CVE-2026-136270), OpenSSL 3.5.10-1~deb13u1 (CVE-2026-107494,
  CVE-2026-124709) and zlib 1:1.3.dfsg+really1.3.1-1+deb13u1 (CVE-2026-85091, CVE-2026-76844)
  itself. `OS_FIXES` is now empty, and the `os-fixes` stage builds with an empty list instead of
  failing, so the next fix the base lacks goes back in the same way.
- Remote stack: a click in a panel or a window that Streamlit reruns alone (the Files and Baseline
  windows, the Gantt chart and task panel, "Show the sets of", the reading progress, the Overview's
  score cards) now checks the reader first, like a run of the whole page: a reader removed from
  `readers/emails.txt`, ended from "My sessions" or past the 8 h or 30 min limit gets "Sign in
  again" at that click instead of reading on (OWASP ASVS 5.0.0 7.3.1, 7.3.2, 7.4.2, 7.4.3, 7.4.5;
  ADR-0031). A click there counts as an action for the 30 min limit; a poll on a timer does not.

- No scan exception is kept: a HIGH or CRITICAL finding with a fix is built into the image. The app
  image lays OpenSSL 3.5.10 over its distroless base (CVE-2026-107494, CVE-2026-124709). Tailscale
  moves from v1.104.7 to v1.106.4 (golang.org/x/net fixed, CVE-2026-78661) and is now built by
  `deploy/tailscale/Dockerfile` with the Alpine fixes the release does not carry, published as
  `ghcr.io/xerscope/xerscope-tailscale`: on the host, pull the new image (the package is private
  until made public, docs/deploy.md §2), copy `deploy/compose.yaml`, recreate the stack. The CI's Trivy moves to
  0.77.0, built with its OpenSSL fix. `deploy/tailscale.trivyignore.yaml` and
  `.github/trivy/self.trivyignore.yaml` are deleted.
- Caddy image: `deploy/caddy/Dockerfile` raises github.com/klauspost/compress from v1.20.1 (required
  by Caddy 2.11.9, the latest release) to v1.20.2, CVE-2026-116591 (zstd denial of service); the build
  fails unless the binary records v1.20.2. github.com/go-jose/go-jose/v3 v3.0.5 (CVE-2026-116587)
  has no fixed release: the scan lists it and does not fail on it.

- The last two inputs of the published images that were not pinned are: the build backend
  (hatchling 1.33.0 and the five packages it installs with it) is exact, with the SHA-256 of each
  wheel, in `pyproject.toml` (`[tool.uv] build-constraint-dependencies`) and `uv.lock`, and the
  image's build refuses a build dependency without a hash (`uv sync --require-build-hashes`); the
  `# syntax=` line of the three Dockerfiles names `docker/dockerfile:1.29.0` by digest instead of
  the tag `1.7`. Both are bumped by hand (ADR-0026). `uv` 0.13.0 or later is now required to work
  in the repository.

- Remote stack: each reader signs in with their own passkey (Pocket ID on a second Funnel
  node, oauth2-proxy behind Caddy's `forward_auth`), replacing the shared basic-auth login;
  sessions last 8 h at most and end after 30 min without action; a reader removed from
  `readers/emails.txt` loses their open pages; "My sessions" lists and ends a reader's other
  sessions; every hop inside the stack is TLS with an internal CA (`deploy/pki.sh`); the
  device flow, PAR and PKCE `plain` never reach Pocket ID (ADR-0031). `deploy/.env` changes:
  `XERSCOPE_USER` and `XERSCOPE_PASSWORD_HASH` go, `TS_AUTHKEY_AUTH`, `XERSCOPE_HOST`,
  `XERSCOPE_AUTH_HOST`, `XERSCOPE_AUTH_PATH` and `XERSCOPE_OIDC_CLIENT_ID` come (docs/deploy.md
  §3). Pocket ID answers only through its own secret entry, 404 otherwise.

Work since the changelog was started: the conformity plan and the global audit of 2026-11 (their
reports are kept outside the repository; what remains open is in `docs/quality-plan.md` and
`docs/backlog.md`).

### Added

- Earned value, section Earned Schedule min-max: ESmin and ESmax of Ballesteros-Pérez et al. (Automation in
  Construction 103, 2019), the Earned Schedule read activity by activity, and the two finishes they forecast,
  AT + PD − ESmin and AT + PD − ESmax; the page names the task that sets each and lists every task with its
  position on the baseline. Each activity is placed on its own baseline calendar; level of effort is left out
  unless **Include level of effort** is on (`analysis/earned_schedule_min_max.py`, docs/formulas.md 3.1).
- `xerscope sample --units 120`: the demo series on a large project (over 3,000 activities, areas, units and
  disciplines), with consistent dates; `scripts/gantt_check.py --units` runs the browser checks on it.
- Messages page: what reading the files said, one row per message with its category (calendars, codes, dates,
  values, structure, limits), the files it comes from and the rows it counts summed over them, filterable by
  category, each file's own line on demand. Overview says it in one line ("N messages while reading the files,
  M to check", the limits) linked to the page, instead of one warning box per line and per file; the sidebar
  shows the count from every page. The lines are structured where they are made (`xer/load_warnings.py`) and
  grouped by the store (`SnapshotStore.messages`).
- Documentation: a user guide (`docs/user-guide.md`, French in `docs/user-guide.fr.md`) laid out as
  concepts, a first run on the demo series, one how-to per goal, reference, troubleshooting, limits and
  glossary; an IT deployment guide (`docs/it-deployment-guide.md`, French in
  `docs/it-deployment-guide.fr.md`) for hosting on an internal server: flow matrix, accounts and secrets,
  container hardening against ANSSI-FT-082, origin of the images, procedures, known gaps; a formula sheet
  (`docs/formula-sheet.md`, French in `docs/formula-sheet.fr.md`): every calculation with the funnel that
  cuts its population, and funnel diagrams per standard. The README
  sections "Command line", "Web app" and "Definitions that matter" moved to the user guide.
- Baseline window: undecided updates naming the same baseline share one choice; their candidates are shown side by
  side (status date, tasks, evidence), the one held by a copy of the project made at the update's status date is
  suggested and taken in one press, and the BAC, PV, EV and SPI on each are given on demand. Nothing is applied
  without the user.
- Earned value: SPI and SPI(t) since the baseline was made, when it was made with work under way (DCMA PAM 200.1,
  3.1.2.1); the forecast finish at the plan's pace; the weeks whose earned and actual hours do not add up
  (GAO-20-195G, chapter 19). No existing figure changes.
- Report page and `xerscope report` (docs/report.md, ADR-0034): choose, order and rename the sections, comment
  on them, and download one HTML file that opens offline and prints to PDF, for a week or for a month. The month
  is read week by week and asks the reason of each change made to the plan. Layouts are TOML files; three are
  built in for each period. The menu now shows every page instead of folding the last ones.

- Delay analysis, "Slip by task code" (formulas.md §5.4, ADR-0033): the week's slip due to progress by value of
  a P6 activity code. Each task's own delay is separated from the one its predecessors passed on, each value
  is replayed alone, and the overlap between values and any part not attributed are shown. No existing
  figure changes.
- `xerscope dalux FILE`: a Dalux list export (XLSX) read from disk and counted by status and lot;
  `--template FILE` writes the column file to edit (titles, open and closed statuses, date formats),
  `--columns` reads with it. New dependency:
  python-calamine (docs/adr/0035).
- `xerscope dalux FILE --columns TOML --xer UPDATE.xer`: each item linked to the activities of its room and
  lot, read as P6 activity codes named in the column file, with a table for the names that differ. Several
  activities stay to confirm, none is chosen; `--out` writes the links to a CSV (docs/adr/0036).
- Two alerts in that command, against the latest update of `--xer` only: DX-01, an open item on a finished
  activity; DX-02, an item open for more than 14 days (`--max-open-days`) on the longest path. What could
  not be judged is counted (docs/adr/0037).
- Page Site items: the same alerts from a Dalux export and a column file uploaded in the app, each opening
  its task in the Gantt.
- The look of the app, in both themes: neutral paper in the light one, anthracite in the dark one, Hanken
  Grotesk for the titles, IBM Plex Sans and IBM Plex Mono for the rest, served by the app itself. The pages
  are in one menu on the left, six entries at every screen width (Overview, Schedule, Changes, Progress, Quality,
  Reports), and the pages of an entry are tabs above the page. The addresses of the pages do not change.
- Overview: its title says when the project finishes and the working days lost since the first update; "To look at"
  lists the finish that went later, the PPC, the SPI and the P6 checks under their thresholds, each with the page
  that explains it. The percent
  complete and the SPI join the figures; the scores and the updates loaded are folded. No figure changes.
- Gantt & WBS: the chart takes the page's width, with four scales and a fit to the sequence shown. The full
  part of a bar is the work done, a hatched bar is complete, a thick frame is a negative total float, an
  amber line under a bar is the longest path; the figure after a bar is its move in working days. The
  relationships are drawn over the bars as P6's Trace Logic draws them (solid = driving, dashed = not),
  chosen among None, Longest path, Driving (P6 dates), Driving (recalculated) and Changed, with what changed since the update compared with:
  green = added, violet = type or lag changed, pink dashed with a cross = deleted. The chart is drawn first and its
  relationships a moment later, so that the page opens as fast as before on a large schedule. The readout adds negative float,
  SPI, BEI and CPLI (as Earned value and Schedule health compute them); the WBS branch, the filters and the two switches are in one
  popover, the figures under the chart; rows, relationships and scale are three lists of the chart, there in full
  screen too. The full screen covers the page and is left by its button or by Esc. The column titles, the relationships and
  the figures say in a tooltip what they are in P6, DCMA 14-Point or EVMS terms.
- Gantt & WBS: the filter "Date in a period" keeps the tasks whose start, finish, early or late date falls between two
  days.
- Gantt & WBS: the filter "Driving tasks only" keeps the open tasks on the longest path, as P6 flagged them ("P6
  only") or, when P6 flagged none, as recalculated. In Ask, "driving" and "longest path" no longer keep finished
  tasks.
- Gantt & WBS: "Driving (P6 dates)" says which relationships drive on the dates P6 stored, without recalculating
  them; it is what the chart draws solid. "Driving (recalculated)" keeps the former reading.
- Ask the schedule proposes filters instead of choosing one: each word opens a list of what it may mean in the
  schedule (a WBS branch, a task code, words of the task names, start or finish in a period), each with the tasks
  it gives, and nothing is applied before a click (ADR-0042). A word found nowhere is named and left out.
- Gantt & WBS: a task picked opens its sheet beside the rows: its dates, all it waits for and all it drives.
- Gantt & WBS and Tasks: the columns are resized by the edge of their title, with the pointer or the arrow keys.
- Gantt & WBS answers at once on a large schedule: a click is marked before the page has computed the rest, the
  relationships are counted once and not once per relationship, a scroll keeps the rows already drawn. On a
  synthetic schedule of 4,000 tasks and 8,000 relationships, a click is marked in 0.06 s instead of 0.8 s,
  and sends 0.5 MB to the browser instead of 3.6 MB.
  Each click also left the chart drawn before in memory: it no longer does.
- Tasks: a click on a task no longer sends every row to the browser again: 0.13 MB instead of 1.6 MB on the
  synthetic large project (`xerscope sample --units 120`).
- Tasks: the Ask field of the Gantt, with the same readings; the tree keeps the tasks of the filters picked.
- PPC: the Ask field gives the PPC of the week of any set of tasks, read in the update that made the commitments,
  beside the PPC of the whole.
- Changelog, Milestone trend, Schedule health: the Ask field. It narrows the list of changes, picks the milestones to
  follow (six at most), and narrows the items listed under each check; no result of a check moves.
- Ask on Tasks and PPC: "critical" and "near critical" found no task; they read the same tasks as on the Gantt.
- Gantt & WBS: Trace Logic, named as in P6, replaces the breadcrumb of the task panel. It takes the page, opened
  from the sheet or by a long press on a task. The task stands between its predecessors and successors, every
  one of them from the first level on, one box per level, up to six levels on each side; a crowded level is
  folded into columns. It is moved by a drag from anywhere and zoomed with the wheel or the keyboard. A click
  on a card traces that task, "Previous task" comes back. A card gives the dates, the total float and one cell
  per update, marked where anything changed; a relationship gives its type, its lag and its change; what
  changed at each update is under History. No figure changes.

- The Report page is set aside: out of the menus, still at `/report`; the command `xerscope report` is unchanged.

- Reader (XER-01): a cell the file fills but the reader cannot type (a number or a date it cannot read, an
  infinite number, a date outside 1900-2200) still reads as blank, and is now warned of by table, column,
  count and Activity ID; an unreadable PROJECT.last_recalc_date says where the status date was taken from.

- Earned value: the Earned Schedule figures in three groups, one per question (where the project stands, at
  what pace, whether it ends on the planned finish), the pace of the last four weeks and since the first
  update as figures, a paragraph putting the figures in words (TSPI read on Lipke's band), and the weeks the
  4 weeks' figures add up. No figure changes.

- Baselines: a `baselines` subfolder of the updates' folder holds baseline files, .xer or P6 XML, offered as
  the separate baseline file under "baselines/<name>" and never read as updates, so a baseline exported as
  its own XER can be picked on a locked server even under the name of an update. A baseline XER that holds
  several projects (the project and the baseline exported with it) gets a project picker in the window.
- Health: each check that reads a baseline names in its row the one it was measured against, "name
  (Project ID) · kind"; Debug block 5 lists, for each update, the project and the baseline it points to
  and the baseline used.

- Baselines: a P6 Project Baseline held in the file is named as P6's Maintain Baselines names it, its name
  then its Project ID ("Terminal works - B1 (BL, P6 Project Baseline in two.xer)"); the Project ID alone
  when the file holds no name. The sidebar says in one line when updates measure earned value against a
  user's primary baseline in P6, which the file does not carry.
- Baselines: a page warns when P6's Update Baseline changed the baseline after the update's status date
  (Last Update Date, from the XER or the P6 XML): it may no longer be the plan the update was measured against.
- Baselines: `Baseline.kind` and `found_by` say how the baseline of an update relates to it (in file,
  exact, probable, chosen, fallback, planned, series) and what found it; set by every path of the app,
  read by one classifier (`app.baselines.kind_of`) for the context banner, the sidebar and the Debug
  page, so a baseline read from the export is no longer called "in file". An update left undecided by the
  resolution (the versions of the export around its project hold different baselines) is not measured,
  not even by the fallback, until the Files and baseline window gets a choice for it: one of the two
  candidate baselines (applied as "chosen", alerted like a probable one) or the fallback.

- Earned value page, Earned Schedule (Lipke, "Schedule is Different", 2003; formulas.md §3,
  `evm.earned_schedule`): the plan reached as a date, the time gap in days and SPI(t), read on plan
  time (the working time of at least one of the baseline calendars of the tasks measured); SPI and pace
  over the last four weeks and since the first update, the forecast finishes and TSPI with the hours
  needed to hold the planned finish; the weeks of the window one by one, the lag a baseline copied from
  a project under way carries, and what each change of baseline absorbs. None is computed on the
  update's own planned dates, which P6 moves with the early dates until a task starts.
- Earned value page: the earned value, the Earned Schedule and the BEI on the tasks of a P6 activity
  code (`evm.update_and_baseline_of_code`, `baseline.restricted`).
- PPC & progress page: the results filtered by a P6 activity code; the code picker is
  `app/code_picker.py`, shared with the Gantt.
- Debug, block 9: EV - PV of the Earned Schedule's tasks by status (`evm.schedule_gap_by_status`), and
  the user defined fields that hold a value in the project (`Snapshot.udf_fields`, UDFTYPE / UDFVALUE).
- Debug, block 2: the expected finishes counted by form (status, type, constraints, FF / SF
  predecessor), counts only (`app/expected_finish_forms.py`).
- Rules: every generic rule returns its population funnel as the P6 checks do (`float`,
  `constraints`, `no_resource`, `lag`, `relationship_type`, `missing_logic`, `dangling`,
  `invalid_dates`, `late_vs_baseline`, `bei`), so "show funnel" counts what each exclusion took out.
  Rows, counts and flagged tasks unchanged.
- Files window: a folder typed in it is read only under one root (`XERSCOPE_FOLDER_ROOT`, else the
  folder of `XERSCOPE_DATA`, else the home directory); a folder outside it is refused.
- `tests/reference/fetch_p6_heldout.py` also checks out the two P6 probe folders on expected finish
  of the pinned corpus.
- PPC & progress page: lookahead reliability, Tasks Anticipated and Tasks Made Ready of the
  week against the plans of 1, 2, 4 and 8 updates before (Hamzeh, Ballard & Tommelein 2012,
  figure 5; `progress.lookahead_series`, formulas.md §4), with every week's counts.
- Rules for a company standard (`xerscope standards --rules`, formulas.md §2.5): `on_data_date`
  (activities starting or finishing on the data date); `float` with `op = "between"` and
  `value_max` (a float band, bounds included, reversed bounds refused on load); `missing_logic`
  exemptions `single_project_start` / `single_project_finish` (one task only, a shared date
  passes none); `relationship_type` with `zero_lag` (type and zero lag together) and `listed`
  (the links of the type instead of the others); `no_resource` with `kind = "labour_units"`
  (budgeted labour units above zero); `lag` with `unit = "project_pct"` (a limit as a share of
  the project's working hours, `Snapshot.project_work_hours`). Built-in standards unchanged.
- Overview: a score card for every standard the app lists (the `--standards` folder and the
  session's uploads), not only the four built-in ones.
- Schedule health: a standard uploaded on the page is in the picker on the run that loads it; the
  population steps of a standard of your own name its `source` text.
- Standards: a metric's optional `item` ties it to a criterion of the source; the score counts
  criteria (an item fails when one of its metrics fails, the card names which). P6-10a and
  P6-10b are one item: the P6 score reads 17 criteria for 18 metrics (formulas.md §1.6).
- Remote deployment: the Content-Security-Policy confines the page to the site (`default-src 'self'`,
  `connect-src 'self'`, scripts from the app and Streamlit's one inline bootstrap by hash, fonts and
  images from the app): the browser can contact no other host. The page icon is an emoji the browser
  draws itself; the Material icon it replaced was fetched from fonts.gstatic.com on every visit.
- Remote deployment: the HTML shell (`/`, `index.html`) is `Cache-Control: no-store` like the
  downloads; the browser keeps the public JS chunks only.
- Remote deployment: `XERSCOPE_STANDARDS` points at the exports folder, so a standard of your
  own (.toml) dropped beside the exports is read at each start (`deploy/compose.yaml`,
  docs/deploy.md §5).
- Delay analysis page and `analysis/forensics.py`: the half-step reading of each week (AACE RP
  29R-03 MIP 3.4, contemporaneous split: the bifurcated, half-stepped update). The previous update
  is rescheduled with the update's changes applied one step at a time (progress as 3.4.K.4.b
  defines it, then scope, durations, logic, constraints, calendars and options): the finish before
  replanning and the week's slip, then what the replanning did; how the finish is held (last task,
  Must Finish By, Mandatory Finish), the longest path's float, the series over every update
  (formulas.md §5.1). The baseline is not read. A week whose recalculated finish is not the one P6
  stored in the file is flagged: its shifts may be the recalculation's.
- Delay analysis: the longest path of each update against the one before (`analysis/longest_path.py`,
  AACE RP 29R-03 3.4.E.9 and SVP 2.3.B.6): the tasks that stayed, entered, were finished, or are
  still open and left the path, per week and over the series (formulas.md §5.2).
- Debug, block 3: the recalculated finish against the file's, the tasks where the recalculated early
  dates first differ from the stored ones, and the same tasks counted by form with no Task ID and no
  date (formulas.md §5.3). The Delay analysis warning points to it.
- Delay analysis: the week's commitments made on the previous update's longest path, kept or not,
  and their PPC beside the week's PPC in the series (formulas.md §5.2); where the week's
  revisions fall, within the lookahead (6 weeks, `Settings.lookahead_weeks`) or beyond it
  (formulas.md §5.1).
- Changelog: categories Calendars (working time changed) and Options (scheduling option changed,
  Must Finish By included); "remaining duration cut" on work not started (formulas.md §5).
- Supply chain (plan bloc F): the published images carry BuildKit's SLSA provenance
  (`mode=max`), an SPDX SBOM and a GitHub build-provenance attestation of their digest
  (AUDIT-DEP-02); CodeQL on the Python sources runs on `main`, pull requests and weekly, the
  OpenSSF Scorecard on `main` and weekly (AUDIT-DEP-04); `tests/test_fuzz_parser.py` fuzzes the XER
  boundary with Hypothesis (`parse_bytes` and `build_snapshot` return a value or raise
  `XerError`, never another exception), 200 examples locally and 1000 under
  `HYPOTHESIS_PROFILE=ci`; this changelog.
- `docs/deploy.md`: how to read an image's digest from ghcr.io, verify its attestation, pin
  it in `.env` and bump it (AUDIT-DEP-01); how a release is cut; how to check with
  `docker inspect` that `TS_AUTHKEY` has left the tailscale container (AUDIT-DEP-03).

### Changed

- Remote stack: the host is a Linux machine with Docker Compose, no longer a Synology NAS. docs/deploy.md is
  rewritten for it. The lexicon folder defaults to `deploy/lexicon` instead of `/docker/xerscope/lexicon`: a stack
  that relied on the old default sets `XERSCOPE_LEXICON_DIR`.
- `XERSCOPE_LOAD_WORKERS` is followed above 2, up to one process per core; unset, the app still reads two files at
  once at most.

- Every dependency at its latest release: urllib3 2.8.1 (CVE-2026-141412 to -141415), PyYAML 6.0.5
  (CVE-2026-142207), Streamlit 1.69, uv 0.14 and, to build Pocket ID's pages, vite-plus 1.11.1 (three
  advisories). Held back by another package: numpy (Python 3.11), pyarrow and mando.

- Delay analysis: a step of the week that changes nothing the recalculation reads is not rescheduled. The
  series of 8 updates of 3 000 synthetic activities: 16 s → 11 s, 26 recalculations instead of 50, same table.

- The changelog between two updates reads whole columns instead of one cell at a time: 5.9 s → 1.4 s for
  84 000 changes on 30 000 synthetic activities, same table. Changelog, Delay analysis and the report read it.

- The labels Ask offers for the words it does not know come 2.4 times faster (2 500 labels: 0.38 s to 0.16 s).

- Delay analysis reads each pair of updates once per session: the series does not read the picked pair
  again, and another update picked after the series shows at once. No figure changes.

- Gantt: four timescales, Project, Quarter, Month (the default) and Week, each at a fixed density in the
  browser (px per day), so a long project stays readable and Week is no longer limited to 12 weeks. The
  timeline and its scale scroll sideways together under the activity columns, which stay in place (the year
  or month of the scale stays at their edge while it is in view); the page opens on the status date, and a
  change of scale keeps the date under the middle of the timeline, at the ends of the project too. The last row
  is no longer cut when the toolbar takes two lines. Project fits the whole project in the
  width, as Month did; "Whole project" is that scale with every branch open and the number columns hidden.
  No computed value changes.
- Text a reader or a file supplies is read in time linear in its length: a standard's target, a column
  filter, a file's label, and a P6 XML export whose name is a CDATA section (32 000 blanks after a target
  took 4 s, now under 0.01 s). A folder of more than 256 exports has its headers read once, not on every
  click. Ask merges the lexicon once per sentence, not once per WBS node.
- Milestone trend: the chart is wide, not close to a square (640 px high instead of 760, over the page's width).
- Audit opens on P6 Check Schedule, as Schedule health does; it opened with no standard picked. A series of
  more than 64 files is no longer read again whole when one more file is read.
- CI: a pull request labelled `move-only` is checked by the new job `moved-code` of the `tests`
  workflow, which runs `scripts/same_code.py` against the base of the pull request and fails on a
  definition of `src/xerscope` that differs. Until now the script was run by hand only (ADR-0012).
- CI: the `test` job of `tests.yml` sets `HYPOTHESIS_PROFILE=ci`, so the fuzz tests
  (`tests/test_fuzz_parser.py`, `tests/test_fuzz_ask.py`) draw 1000 examples per property on every
  run, Windows included on the Monday run; until now no workflow set it and CI drew 200.
- Delay analysis opens on the picked pair of updates; the series over every update ("Every
  update") is computed on request, by a button, once per session. No figure changes.
- The comparison of the recalculated dates with the stored ones (INT-01, Debug) reads whole columns
  instead of one cell at a time: 6.4 s → 0.4 s on 30 000 synthetic activities, same table.

- Files and Baseline are two short windows instead of one long one: F opens Files, B opens Baseline, and a
  link in the foot of each shows the other with what was ticked or chosen kept; Done applies both and stays
  in view as the window scrolls, with the reasons it is blocked above it. A series just read asks for its
  baseline in the Baseline window alone. Esc, the cross and a click outside still drop everything.

- Files window: a file that cannot be ticked has its box disabled, with the reason on its line: cut short
  (no `%E` end line), unreadable, or sharing its status date with a ticked file (a file cut short was
  listed as readable and ticked by Select all; two files of one date ticked by hand read nothing and
  unloaded the series). Of files sharing a status date, tick the one to read: the others are disabled while
  it is ticked, and an unticked one can be the separate baseline file. Uploads are described like the
  files of a folder (project, status date, tasks). A separate baseline file is described and checked in the
  Baseline window, and Done waits while it cannot be read.
  The empty page shows the errors of the read the sidebar shows.

- Reader: a coded value that is a P6 code but for its case ('TT_TASK', 'TK_COMPLETE', 'PR_ff') reads as that
  code in TASK.status_code, task_type, complete_pct_type and TASKPRED.pred_type, before milestones, LOE,
  resource-dependent activities, statuses and relationship types are derived, and is said once per value with
  its rows ("TASK.task_type 'TT_TASK' read as TT_Task: P6 writes 'TT_Task' (165 rows)"). It read as no P6 code
  (a task-dependent activity, a started one, a physical %, a link left out of the recalculation). A value that
  is no P6 code keeps its reading; its warning now ends with the row count. "268 holidays or exceptions
  inherited" in the plural.

- Baseline dates of a separate baseline follow the earned value basis, as P6's BL Project Start / Finish
  do: the planned dates of the baseline's activities with "Budgeted values with planned dates" (the
  default), their current Start / Finish with the two "current dates" options. They were the current
  dates whatever the basis. Late activities, BEI, finish variances, the Gantt and the MTA read them, so
  their results can change for an activity already started when the baseline was taken, or whose
  baseline was changed and not rescheduled. A result that reads a baseline is computed again when the
  basis changes. Sources and what remains unverified: `docs/standards.md`, P6 Check Schedule.

- CPM against the held-out P6 23.12.1 corpus (`tests/test_p6_heldout.py`, docs/cpm.md): from 89.4 % to
  99.6 % of its 54,726 values identical, `FLOORS` raised with each step. An unstarted milestone with
  an expected finish sits at it, under a Mandatory Start at the later of the two; with an expected
  finish in force a Mandatory Finish no longer pins work not started (the late finish is the lesser of
  the successors' bound and the date) and Finish On / Finish On or After lose their early side; work
  under way is no longer pinned by a mandatory date in the backward pass; no free float on unstarted
  work under a primary mandatory constraint nor where an expected finish is in force; only the primary
  constraint pins, the second one bounds beside it; the project's late finish caps a pinned date.
  Resource-dependent work is placed forward and back as P6 places it (`analysis/resource_placement.py`),
  As Late As Possible included; under a Mandatory Finish it runs on from the pinned start; a finish
  floor moves it by its start; its start float runs to the late finish less its span; an assignment
  without units per hour lasts its own window. The corpus scorer schedules each case with the float
  type P6 held.
- The app's front (`docs/refactor-front-plan.md`): one number formatter and one missing-value dash; a
  "How to read" popover beside every chart and metric table (texts in `analysis/explain.py`, one
  panel, `app/explanation_panel.py`) and a help text on every widget; one table contract (labels and
  help in `ui.COLUMNS`) and a caption for an empty table; one house style for the charts
  (`app/theme.py`), the table filters in `app/table_filters.py`; `app/state.py` split by concern
  (`session`, `loading`, `files_window`, `downloads`, `baselines`), one direction of imports; the Activity page removed,
  the Gantt's task panel giving the same access; the Delay analysis churn chart removed
  (`viz/charts.build_path_churn`), the churn table under it carrying the same counts; the Gantt sized on the rows it draws.
- The baseline each page reads (P17): Health, Audit, the BEI and the Gantt read the file's own P6
  Project Baseline when it holds one (`baselines.baseline_for_checks`), else the window's choice; the
  cumulative earned value reads the origin of the series (`baselines.origin_baseline`), and the switch
  "P6 view: the file's baseline" the update's own; the context banner names the rule the page applies.
- A series just read waits for its baseline: the Files and baseline window opens on its Baseline
  section, and nothing is computed against a baseline before Done there.
- Audit: the settings form asks for the rule's parameters, then for the target, and states the
  settings in sentences; `value_max` is asked for under a band (`op = "between"`) only. Field outlines
  reach a 3:1 contrast on every background.
- Remote deployment (Caddy): each connection is closed after its response, except a WebSocket
  handshake; the app's cookie is marked Secure; `_stcore/metrics` and `_stcore/agent/openapi.json`
  answer 404; the Content-Security-Policy adds `object-src 'none'` and `base-uri 'none'`, HSTS
  `includeSubDomains`. The CI job `deploy` fails when the secret path prefix reaches Caddy's log.
- `tests/test_architecture.py` reads every import form of an app module (`from xerscope.app import ui`
  included) and lists every module. The audit reports are kept outside the repository.
- CPM: `TimeAxis.work` reads one timestamp with `bisect` on lists kept with the axis instead of a numpy
  call per value: a recalculation of the Hotel reference file (4 217 activities) takes 0.38 s instead of
  1.0 s, every schedule of the reference data and the P6 corpus unchanged to the minute.
- The pages, `streamlit_app.py` and the tests import each name from the module that defines it;
  `app/state.py` no longer re-exports what the other modules define. `tests/test_architecture.py`
  guards the app's import graph: the edges between the app modules written in the test, the baseline
  domain reading neither `state`, `loading`, `downloads` nor `cache`, `state.py` imported by the pages
  only, no cycle.
- `app/baselines.py` (1 338 lines) cut by responsibility, no behaviour changed (`scripts/same_code.py`:
  same code): `app/baseline_file.py` (the separate baseline file), `app/baseline_export.py` (the P6 XML
  export in use and the resolution), `app/baselines.py` (`baseline_for` and the paths that build the
  Baseline of an update), `app/baseline_window.py` (the window's Baseline section),
  `app/baseline_warnings.py` (the sidebar's Baseline line and its warnings), `app/cache.py` (`memo`,
  the checks' results, the score job); the parse cache and `_cache_for` in `app/session.py`, the exports
  and `costs_shown` in `app/downloads.py`. Dependencies run one way, no cycle; the tests patch
  the module that calls the patched name.
- Finish variance has P6's sign, baseline finish minus finish: a late finish reads negative (the Check
  Schedule report of P6 Professional 26.8, `tests/test_p6_checksched.py`), in the late activities and on the WBS
  nodes.
- CSV downloads: one writer (`export.csv_bytes`), floats to 4 decimals, dates as P6 writes them.
- Funnel stack, CVE-2026-97054 (Go `net/http`, fixed in Go 1.27.4): `tailscale/tailscale`
  v1.104.4 → v1.104.7 (Go 1.27.4); `deploy/caddy/Dockerfile` on Caddy 2.11.9 (its builder holds
  Go 1.27.4, the build checks it), x/net replaced by v0.63.0, the go-jose/v4 replace dropped (2.11.9 requires the
  fixed v4.1.6).
- Licence: from this change on the project is proprietary, all rights reserved (`LICENSE`,
  `NOTICE`, `pyproject.toml`); the revisions published before it were under Apache-2.0.
- `deploy/compose.yaml`: `:latest` stays the default for a first start, the documented
  setting for a host is a release tag with its digest (AUDIT-DEP-01).
- `deploy/caddy/Dockerfile`: the two caddy base images are pinned by digest, as the app's
  `Dockerfile` already pins its bases (AUDIT-DEP-01).
- `.github/workflows/image.yml`: the job declares its own permissions (`packages`,
  `id-token`, `attestations` write; `contents` read).
- `.github/workflows/attribution.yml`: a pull request whose branch name carries a tool's name
  fails, as its commits, title and description already do; a merge commit writes the branch
  name into its subject on `main`.

### Fixed

- Trace Logic, History: a relationship whose type changed (FS to SS) counts as one changed, as in the Gantt and the
  changelog, and no longer as one added and one deleted. A click on a count lists the relationships behind it.
- Earned value: the "0.95" of the alert threshold is no longer written over the first point of an index; the sentence
  above the chart gives it, highlighted.
- A folder of updates that cannot be reached, or emptied of its files, is said in the sidebar; the page stopped on an
  error. The updates come back when the folder answers.
- Large screens scaled at 300 % (a 4K meeting room screen leaves 1280 x 600 px to the page): the title no longer
  covers the context line, no label is cut, the rows of the Gantt start higher, and the timeline keeps at least
  40 % of the width beside a task's sheet. Without scaling, the text pages stop at 1,800 px of width.
- Milestone trend and the indices of Earned value: the labels at the end of the lines no longer print on each other
  when several lines end close together. Two milestones that finish on the same day have a label each, one above the
  other: the one they shared was cut on the right of a phone. So were, in Earned value, the label of the BAC, now on
  two lines, and that of EV / AC, whose "(baselined work)" is left to the legend. The curves of these two charts take
  the width that the labels took inside the plot.
- The Files window on such a screen lists its files at once: at 853 x 400 px (1440p at 300 %), five or six in sight instead
  of none. The upload and the folder stand side by side, and the window has one scroll. The Baseline window shows
  whole, Done included.
- On a phone, the menu closes once an entry is picked, instead of staying open over the page; the keyboard goes on
  from the page.
- Gantt & WBS: on a small screen or one scaled at 300 %, the commands above the chart hold on two lines again, not
  three; **Scale** now comes before **Relationships**.
- Gantt & WBS: a task picked while its bar is wholly out of view brings the timeline to it; a bar in view, even in
  part, leaves the timeline where it is.
- Gantt & WBS: the first click on a task scheduled every update for tabs that were shut. History and Floats and
  constraints are now read once open: 5.2 s → 0.9 s on 3,243 synthetic activities and 8 updates.
- Gantt & WBS: a click on a task could be undone a moment later, when the page ran again before the browser had
  shown the pick (the logic asked for, another control used): the Task list under the chart sent its former value.
- The option selected in a row of choices keeps a 4.5:1 contrast under the pointer (4.31:1 before; WCAG 1.4.3).
- DECM 06A504a and 06A504b compare the actual dates by calendar day: an actual start moved from 08:00 to 09:00
  the same day was counted as changed.
- The DECM texts no longer say that DCMA applies v8.0 "from FY2026", nor that the 06A401a constraint is "six months"
  before the baseline finish: the specification sheets say neither.
- `check`, `report` and `pv-compare` with `--baseline export.xml` read the baseline the update names
  (`sum_base_proj_id`), as the app does, when a P6 XML export holds several. They read the export's own Project
  Baseline: P6-12, for one, could count a task late against a baseline that was not the update's.
- On Windows, a CSV export ends its lines as it does on Linux (line feed), and the files of a folder are listed
  in the same order.

- The menu shows every page: with the Messages page added, Streamlit folded it and Export was behind "View more".

- Remote app: the first sign-in after each start of the app is no longer refused as "The app
  restarted since you signed in". The start is now taken when `xerscope app` launches the server
  (`XERSCOPE_STARTED`), not when Streamlit first imports `app/sign_in.py`, which happens after that
  sign-in.
- Held-out P6 score: an activity P6 scheduled and xerscope's recalculation did not is scored as six
  values that differ instead of being skipped, so a CPM change that loses an activity can no longer
  raise a set's share. WBS summary activities stay out of the score, by name. No share moves on the
  corpus (54,726 values, 54,492 identical).
- CSV files: an index value, an index name or a column header starting with `=`, `+`, `-`, `@`, a tab
  or a carriage return is neutralised as a cell is (CWE-1236, ADR-0023); `recalc --out` wrote the
  Activity ID of the imported file as is.
- Critical path test (DCMA-12, DECM 06A401a): when a date holds the delayed activity's own finish
  in place (a Mandatory Finish or a Finish On or After later than the delayed logic), the finish
  does not move and the test fails; it passed as "a calendar effect, the whole delay reached the
  finish".
- Ask the schedule: an Activity ID made of digits only ("1000") finds that activity, where it was read
  as a number and dropped without a word; a negative threshold keeps its sign ("float < -5 d" was read
  as below 5 days); "finish" without a date is no longer read as the status Complete.
- Earned Schedule: the time a week gained is read from date to date. When the first baseline task was
  deleted or renumbered, the week showed no time elapsed and a negative gain.
- Activity code filter: a value picked from the list holds in an update that changed its description.
  That update kept no task, so its PPC and earned value read zero without a message.
- Load: a PROJECT date written with a time zone is read as blank with a warning, as a TASK date is. The
  file stopped the Files window and `xerscope check` with an internal error.
- Calculation box: a check's note is shown literally in the formula and the verdict. An Activity ID
  written as a Markdown link showed as a link.
- `ask-bench --self --anonymize` names nothing of the file: it counts the labels the grammar misses by
  kind. It printed the file name and the WBS codes and names.
- `crosscheck`: an activity placed by a Mandatory date or an expected finish is no longer reported as MPXJ
  contradicting itself when both engines agree; one such report excused every difference of the file.
- Gantt, Ask field: a date range written without years across new year ("finish between 15/12 and
  15/01") no longer ends before it starts when the data date is nearer the January already past than
  the next one: the end of a range is the first such date after its start.
- Gantt, Ask field: a preposition before a week or a month ("due by next week", "starting before next
  month", "finissent avant le mois prochain") bounds the start or the finish, as it does before a day
  or a named month; it was dropped and the sentence read as the activities under way in that period.
- Gantt, Ask field: a French date range written with its articles ("finissent entre le 01/11 et le
  30/11") is read as the range, as "entre 01/11 et 30/11" was; it was read as the activities under
  way on both days, with the verb and "entre" left out.
- Delay analysis: a completed activity carrying a Mandatory Finish no longer reads as what holds the
  project finish; a Mandatory Finish holds it only when it carries the project's early finish, and is
  read before a Must Finish By (ANALYSIS-01).
- Overview: a standard uploaded again under the same id is scored again, and a standard settled in
  error stops the polling and keeps its message (APP-01); the score cards stop polling once every
  score is shown.
- Baselines: the sidebar draws one renumbering line or none, none for a baseline without GUID (a P6
  XML export, whose reader writes the GUID blank) (APP-02).
- Baselines: the sidebar counted an update measured against a probable baseline as one whose P6
  Project Baseline is missing (14 of 20 on a series with 6 exact and 14 probable); it counts, as a
  warning, only the updates with no baseline that are not left undecided.
- Files and baseline window: the "(none)" of the folder's baseline file picker was read as a file
  name, and the folder itself as the baseline file (`IsADirectoryError`), which stopped the window on
  every series read from a folder.
- Gantt: a WBS node and a resource with the same label each get their "Did you mean" button instead of
  stopping the page (APP-03).
- `xerscope recalc FOLDER --out FILE` writes one CSV per file (`<file>_<FILE>`), not every file over
  the one before (TOOLS-01).
- Readings: four Delay analysis tables and the PPC lookahead table get their "How to read"; the
  coverage test reads every table (FEAT-02).
- P6 XML baseline file: the search for its index reads CDATA sections (P6 Professional 20.12 writes a
  project's Id and Name in one), instead of falling back to the full pass.
- Tables: a missing number reads as a dash; the audit sheet's target as text, its TOML block in UTF-8.
  The Files and baseline window opened by itself holds the Baseline section alone, and Done keeps the
  series. `Snapshot.file_baseline` is resolved once per snapshot (the cache key read it on every call).
- Reader (XER-05/06): a tab or a space after the `%E` end tag, and blank names after the last column of a
  `%F` line (tabs an editor left), no longer refuse a readable file. A file with no `%E` and a column named
  twice before the last one are still refused.
- Changelog: a scheduling option and its values are shown under the names of P6's Schedule Options
  dialog ("Define critical activities as: Longest Path"), not the codes of the file (`CT_DrivPath`).
- Delay analysis: a step counts the changes it carries; a rename or a move to another WBS is counted
  at no step (they were counted at the last one).
- Debug, block 3: the counts of the steps table are whole numbers.
- Baselines: "Link renumbered tasks by GUID" renamed the baseline's frame but not the tasks of its own
  file, so P6-13 counted a renumbered task as no longer in the schedule and the BEI due in the baseline
  lost it, while the earned value found it (`baseline.relinked`). A baseline of the P6 XML export that
  cannot be read stopped every page; its update now has no baseline and the sidebar names it. DCMA-13
  (CPLI) reads the baseline finish of the end milestone without a Must Finish By and did not name the
  baseline in its result; it does (`checks.BASELINE_READERS`). The Files and baseline window lists, once
  the files are read, the baseline each file names and what it is measured against; the sidebar's
  message on missing Project Baselines says that P6 writes none in an XER and asks for the P6 XML export.

- Delay analysis: the page no longer stops on a series where an update holds whole hours only and
  the next a fraction of an hour (a remaining duration of 19.2 h): the half-step schedule carries
  the value as it is.
- Parser and model: the findings of the conformity audit (AUDIT-XER, AUDIT-CPM, AUDIT-APP)
  closed by plan blocs A to E are listed here as they land; the crashes the fuzzer still
  finds are recorded in `tests/test_fuzz_parser.py` with their finding.

## [0.1.0] - never tagged

The base the entries above build on: the XER parser and model, the CPM engine checked against P6 exports,
the P6 Check Schedule, DCMA DECM and DCMA 14-Point standards, earned value, PPC, MTA and the
changelog series, the Gantt, the Power BI export, the Streamlit app, the CLI and the Docker
and Tailscale Funnel deployment.

[Unreleased]: https://github.com/Xerscope/xerscope/compare/v1.0.0-rc.1...HEAD
[1.0.0-rc.1]: https://github.com/Xerscope/xerscope/releases/tag/v1.0.0-rc.1
