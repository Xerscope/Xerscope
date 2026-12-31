# ADR-0017: Files read in background worker processes; per-session memo cache keyed on data identity and baseline

| | |
|---|---|
| Status | Accepted |
| Date | 2026-11-06 (`25a0ba9`, #137: files read on worker processes, pages drawn once); the session memo keyed on `data_identity` dates from 2026-11-05 (`d12e576`, #102); the cap of two workers from 2026-11-08 (`ba98b86`, #145); the EV basis in the key of every analysis that reads a baseline, the checks included, from 2026-11-26 (`4e87300`; record corrected 2026-12-18) |
| Scope | `src/xerscope/app/reading.py`, `app/loading.py` (`LoadJob`, `_poll_load`, `background_jobs`), `app/cache.py` (`memo`, `metric_result`, `ScoreJob`, `score_job`, `MEMO_SIZE`), `app/baselines.py` (`data_identity`, `_baseline_identity`, `snapshot_identity`), `app/session.py` (`parsed_snapshot`, `session_cache`), `app/streamlit_app.py` (the `__main__` guard), `deploy/compose.yaml` (`XERSCOPE_LOAD_WORKERS`) |
| Sources | `5a2db20` "App: parsed files are cached per session, not in a process-wide st.cache_data (#17)"; `d12e576` "Performance: one cached result per metric, Health trend on request, narrower cache keys (#102)"; `af57a08` "App: pages linked to each other, one update per session, background reading of the series, UI fixes (#125)"; `25a0ba9` (#137); `ba98b86` "Loading: at most two worker processes; an unusable XERSCOPE_LOAD_WORKERS falls back to the default (#145)"; `52b5fb9` "Performance: fragments and workers, measured (#164)"; `017cb42` "refactor(front): no baseline rebuilt by a rerun with nothing changed"; [docs/architecture.md §7](../architecture.md) (`loading.py`, `reading.py`, `cache.py`, `state.py`); [docs/deploy.md §7](../deploy.md); Python documentation, multiprocessing, "Safe importing of main module" |

## Context

A series is ten to twenty weekly XER exports, several megabytes each. Reading one is parsing plus
building a `Snapshot`: pure Python and pandas work. Streamlit reruns the whole page script on most
interactions, and every page reads the same heavy results (the checks of four built-in standards,
the earned value series, the WBS rollup). Three forces follow:

- Reading the files one after the other in the page run blocks every page for seconds; reading
  them in threads gains nothing, since threads share one core under the GIL.
- A cached result must change exactly when what it was computed from changes: the files, the
  project read from each, the baseline in use and, for earned value, the EV basis. A key too
  wide recomputes for nothing (a change of baseline recomputing the change log); a key too narrow
  shows a stale result.
- The deployment target is a NAS with a memory cap (docs/deploy.md §7): each process reading a
  40 MB export holds about 1 GB while it reads.

A process-wide cache (`st.cache_data`) was used for parsed files at first and dropped: every
session of the process shared it, it had no lifetime, and a parsed upload stayed in memory after
its session ended (`5a2db20`).

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Read every file in the page run, one after the other (before `af57a08`) | simplest | the first page waits for the whole series: "18 files, several seconds each on real exports" (`af57a08`) |
| Read in a background thread only | no process start | parsing is pure Python: threads share one core (GIL), the series still reads at sequential speed |
| **A background thread that hands the files to a `spawn` process pool, capped at two processes, with a sequential fallback (chosen)** | process start and pickling of each `Snapshot` back | memory: one export held per worker; the NAS default is one worker (`XERSCOPE_LOAD_WORKERS` 1 in compose) |
| Cache results process-wide with `st.cache_data` | one line per function | shared by every session, no lifetime: dropped in `5a2db20` for the parse cache |
| **A per-session memo keyed on the data identity, then on what each analysis reads, least recently used out past `MEMO_SIZE` (chosen)** | every call site names its key and what it does not read | a key that forgets an input is a stale-result bug: pinned by `tests/test_cache_invariant.py` |

## Decision

**Reading on worker processes.** On Done in the Files window, a choice with a file the session has not parsed,
one file or more, goes to `loading._start_load` (a choice parsed already is built in the page run), which starts a
`LoadJob` in a daemon thread (`xerscope-load`), seeded with the files the session parsed already
(`_parsed_snapshots`) and ordered most recent first (`files_window.most_recent_first`).
`LoadJob.run` hands the others to `reading.read_updates`:

- `reading.worker_count` takes `XERSCOPE_LOAD_WORKERS` (`WORKERS_VARIABLE`), else `DEFAULT_WORKERS = 2`,
  never above one per core nor above the number of files (until 2026-12-23 two was also the ceiling of the variable,
  set for the NAS of ADR-0025, since given up). A value that is not a whole ASCII
  number of at least 1 (`""`, `"0"`, `"-1"`, `"two"`, `"²"`, `"1.5"`) is ignored and the default
  applies.
- With more than one file and more than one worker, `_read_on_workers` reads on a
  `ProcessPoolExecutor` with `multiprocessing.get_context("spawn")`: a fresh interpreter, never a
  fork of the server and its threads. `reading.py` imports no Streamlit; `streamlit_app.py` keeps
  the app behind `if __name__ == "__main__"`, since a spawned worker runs the parent's main file
  again as `__mp_main__`.
- A pool that cannot start or breaks (`OSError`, `BrokenProcessPool`, `RuntimeError`: no process
  allowed, a worker killed for memory) ends the pool; `read_updates` then reads the files not yet
  yielded in the thread. `XERSCOPE_LOAD_WORKERS=1` reads every file in the thread.
- Any other error of a worker concerns one file: its result could not be handed back (`MemoryError` while the
  snapshot is pickled; "If the call raised an exception, this method will raise the same exception", Python 3.13,
  `Future.result`). The pool goes on and `read_updates` reads that file in the thread (`reading._handed_back`).
- A file the thread never reached, whatever ended it, is named among the files not read (`loading._collect`): the
  series shown is complete, or says which update it lacks.
- Measured (`reading.py` docstring, `25a0ba9`): ten 3.8 MB updates in 3.3 s one after the other,
  1.6 s on four processes, process start included. Two is the most the NAS deployment stays stable
  with, each process holding the file it reads (`ba98b86`); `deploy/compose.yaml` sets
  `XERSCOPE_LOAD_WORKERS: ${XERSCOPE_LOAD_WORKERS:-1}`, to be raised with `XERSCOPE_MEM_LIMIT`.

**The pages wait, then draw once.** `_poll_load`, a fragment run every second, redraws only the
progress bar ("Reading the updates · n/N") and calls `st.rerun(scope="app")` once when the job is
done; the pages then draw on the complete series, never on a partial one.

**Scores in a second thread.** Once the series is read and its baseline set, the Overview's
`score_section` calls `cache.score_job`, which runs the built-in standards on the latest update
in a `ScoreJob` thread (`xerscope-scores`) and writes each standard's results where
`metric_result` reads them (`hold_standard_results`), so Schedule health reuses them; results the memo has dropped
since are written again from the job, so a finished score stays on its card. A new data
set, baseline or standard (`_score_identity`, the standards entering by their repr) cancels the
running job and starts another.

**Neither thread touches the session state.** `LoadJob` and `ScoreJob` fill their own fields
(`results`, `cache`, `done`, `cancelled`); the script run collects them (`loading._collect`,
`score_job`). A new choice of files (`_forget_previous_series`), nothing ticked included, cancels
both jobs (files not started are not read, checks not started are not computed), drops the memo,
the baselines read from the files, the anonymisers and the downloads built. The parse cache is pruned once the new series is read (`loading._keep_parsed`
keeps only the files of that series), so an unchanged file is not parsed twice.

**Synchronous for the tests.** `loading.background_jobs()` is false when `XERSCOPE_SYNC_LOAD` is
`1`, `true` or `yes` (set by `tests/conftest.py`): everything then runs in the page run, and the
Overview offers a "Compute scores" button instead of the score thread.

**The session memo.** `cache.memo(key, function, *arguments, keep=True, baseline=True)` stores its
value in `st.session_state["_memo"]`, never process-wide. The full key is
`baselines.data_identity(baseline) + key`:

- `data_identity` = the files (`signature`: names and content digests), the project read from each
  file, and, unless `baseline=False`, the baseline in use (`_baseline_identity`: the choice, the
  EV basis, the "Link renumbered tasks by GUID" option, an uploaded file's
  digest and project; in "Baseline in each file" mode the pointer of each file, the fallback, the
  choices of undecided updates and the export in use).
- `key` names the analysis and everything else it reads.
- An analysis that reads no baseline (change log, PPC, milestones, exports, forecast) passes
  `baseline=False`: a change of baseline or of EV basis then recomputes nothing for it.
- Past `MEMO_SIZE = 128` entries, plus one per check of the uploaded standard (64 at most, one standard at a
  time), the least recently used goes. `keep=False` returns the value
  without storing it (a series over every update that should not hold each update's frames).

Memory, measured on two generated 4,000-activity updates (`tests/scale_network.py`) after one round of the pages, the
bound lifted (159 entries): beyond the parsed files, the last 128 entries pickle to 211 MB and the last 240 to 212 MB,
one parsed update being 8 MB. 240 is 128 plus the built-in checks on two updates. The bound is 128; widening it is not
decided, since the memo holds far more than a parsed file does.

**One series read at a time.** `LoadJob.run` holds a lock of the whole process: two readers pressing Done together
would parse two exports at about a gigabyte each and pass the memory cap, which ends every session. The second
load waits, and reads nothing if its choice changed meanwhile. One file chosen alone takes its turn too. Outside the
lock, parsed in the page run: a file read again for another project picked in the window (`loading._apply_file_choices`)
and the separate baseline files. A load that is stopped gives the lock back once its
worker processes have ended (`shutdown(wait=True)`), so the next one waits for the files under way, and for a file
already queued to a process (on a 1.1 MB export of 4 000 activities and a loaded 4-core machine: 2.4 to 3.7 s).

**One result per check.** `cache.metric_result(metric, snapshot, store)` holds one `CheckResult`
per (metric as written, update, baseline, EV basis): its key is `("metric", repr(metric), source,
data_date)` under `data_identity()`, and it runs
`run_metric(metric, AnalysisContext(snapshot, store, baseline_for_checks(snapshot)))` on a miss
only. Schedule health, Audit and the BEI of Earned value read the same entry; the health trend
(computed on request) and the BEI series reuse the entries and keep only their numbers. The EV
basis sets the dates of a separate baseline (`Baseline.from_snapshot`), so a change of EV basis
runs the checks again.

Correction, 2026-12-18: until `4e87300` (2026-11-26) the checks left the EV
basis out of their key (`ev_basis=False`, an argument of `memo` and `data_identity` that no longer
exists), and this record still said that a change of EV basis reran no check. The decision (one
memo per session, keyed on the data identity and the baseline) is unchanged.

**No rebuild on a rerun with nothing changed** (`017cb42`): `baselines.baseline_for` is cached in
the session on `data_identity()` plus (file, link) through `session.session_cache`, which empties its
slot when the identity moves; the background load does not parse again a file the session holds.

## Consequences

Positive:

- The first page draws once, on the whole series; on a workstation the series reads about twice as
  fast as one file after the other.
- A rerun with nothing changed recomputes nothing; a change recomputes only what reads it.
- Each session's data and results stay in that session and go with it.
- A worker killed for memory degrades to sequential reading instead of failing the load.

Negative:

- Memory: each worker holds the export it reads; on the NAS the default is one worker
  ([docs/backlog.md](../backlog.md), "App": memory per loaded file).
- Every memo call site must declare what it does not read; a forgotten input is a stale result.
- Two load paths (background and `XERSCOPE_SYNC_LOAD`) must give the same results and errors.
- The page and the score thread hold the same Snapshot, so the same calendars. A `TimeAxis` grows
  by putting a whole new window in place (`xer/calendar.py`, `_Window`), with no lock on the path
  the recalculation takes: two threads may do the same growth twice, never read half of one.

## Verification

- `tests/test_reading.py::test_worker_count_follows_the_variable_and_never_exceeds_the_files`,
  `::test_a_value_above_two_is_followed_up_to_one_process_per_core`,
  `::test_without_the_variable_two_files_at_most_are_read_at_once`, `::test_an_unusable_variable_falls_back_to_the_default`,
  `::test_every_file_is_read_as_one_after_the_other`, `::test_a_stop_drops_the_files_not_started`,
  `::test_a_worker_does_not_run_the_app_script`, `::test_an_unreadable_file_is_named_and_the_others_load`,
  `::test_no_file_is_lost_when_a_worker_cannot_hand_it_back`.
- `tests/test_app_background.py::test_the_pages_wait_for_the_whole_series_then_draw_once`,
  `::test_a_new_choice_of_files_stops_the_reading_and_forgets_the_previous_series`,
  `::test_a_standard_finished_while_the_overview_is_shown_fills_its_card_without_an_app_rerun`,
  `::test_both_load_paths_give_the_same_errors_for_the_same_bad_files`,
  `::test_a_file_the_reading_never_reached_is_named`,
  `::test_an_unread_file_is_read_once_unticked_then_ticked_again`,
  `::test_a_score_job_cancelled_during_a_standard_runs_none_of_its_other_checks`.
- `tests/test_app_cache.py::test_metric_result_runs_once_then_again_for_any_other_input`,
  `::test_metric_result_is_run_again_for_another_ev_basis`,
  `::test_a_check_against_a_separate_baseline_follows_the_dates_the_ev_basis_sets`,
  `::test_memo_drops_the_least_recently_used_entry_past_its_size`,
  `::test_health_audit_and_earned_value_compute_each_result_once`,
  `::test_cached_results_are_left_as_a_fresh_calculation_gives_them`,
  `::test_pages_that_read_no_baseline_are_not_recomputed_for_another`,
  `::test_a_rerun_with_nothing_changed_builds_no_baseline_and_lists_the_folder_once`,
  `::test_a_series_change_reads_only_the_files_the_session_has_not_parsed`.
- `tests/test_cache_invariant.py::test_a_toggled_option_shows_what_a_fresh_session_shows`.
- `tests/test_loading.py` (`load_series` reads the upload, tells the count then each file, does
  not read the same source again).
- `tests/test_docker.py::test_remote_load_workers_follow_the_env_file_and_default_to_one`
  (`XERSCOPE_LOAD_WORKERS: ${XERSCOPE_LOAD_WORKERS:-1}` in the app service of
  `deploy/compose.yaml`, commented in `deploy/.env.example`).

## References

- `src/xerscope/app/reading.py`: `DEFAULT_WORKERS`, `WORKERS_VARIABLE`, `worker_count`, `read_update`,
  `read_updates`, `_read_on_workers`, `store_of`.
- `src/xerscope/app/loading.py`: `LoadJob`, `_start_load`, `_parsed_snapshots`, `_collect`,
  `_poll_load`, `background_jobs`, `_forget_previous_series`, `_keep_parsed`, `load_series`.
- `src/xerscope/app/cache.py`: `memo`, `MEMO_SIZE`, `metric_result`, `_metric_key`,
  `hold_standard_results`, `ScoreJob`, `score_job`, `_score_identity`.
- `src/xerscope/app/baselines.py`: `data_identity`, `_baseline_identity`, `snapshot_identity`,
  `baseline_for`; `src/xerscope/app/session.py`: `parsed_snapshot`, `session_cache`.
- `src/xerscope/app/views/overview.py:score_section`.
- `deploy/compose.yaml` (`XERSCOPE_LOAD_WORKERS`, `XERSCOPE_MEM_LIMIT`).
- [docs/architecture.md](../architecture.md) §7 (`loading.py`, `reading.py`, `cache.py`, `state.py`);
  [docs/deploy.md](../deploy.md) §7.
- Related: ADR-0006 (the series store), ADR-0016 (the app), ADR-0018 (which baseline each page
  reads, part of the cache key).
