# What xerscope became in 2026

Français : [Ce que xerscope est devenu en 2026](whats-new.fr.md)

xerscope reads the schedules you export from Primavera P6, one file per weekly update. It recalculates them,
checks them, compares each update with the one before and measures progress against a baseline. You use it in
a web browser or from a command line, on your own machine or on a server that your team signs in to.

This page is for someone who discovers xerscope. It says what the product does on 24 December 2026, before
version 1.0, and links the pull requests that brought each part. A *pull request* is one change to the code,
with its reason and its checks. Once *merged*, it is part of the product. The full technical record is the
[changelog](../CHANGELOG.md), and the steps to follow are in the [user guide](user-guide.md).

The history of the code starts with its first commit, the first state on record, on 29 October 2026. This page
says nothing about the work before that day. No version has been published yet: until the first one, xerscope
is what its `main` branch, the reference copy of the code, holds.

## Try it on the demo project

You need git, Python 3.11 or later, and [uv](https://docs.astral.sh/uv/) 0.13 or later, the tool that installs
and runs xerscope. Read the [licence](#licence) first: using the code takes a written agreement.

```bash
git clone https://github.com/Xerscope/xerscope && cd xerscope
uv sync --locked
uv run xerscope sample --out data/sample
uv run xerscope app --data data/sample
```

Open `http://localhost:8501` and click **Files** in the sidebar. In the window that opens, click **Select
all**, then **Done**. Choose the update of 31 August as the baseline, then click **Done** again. The [user
guide](user-guide.md#getting-started) shows each step.

The examples of this page come from this demo project, a made-up series of eight weekly updates from 31 August
to 19 October 2026. They read the last update against the first one, unless the example says otherwise.

## The period in figures

| What | First commit, 29 October 2026 | 24 December 2026 |
|---|---|---|
| Lines of Python in the product | 7,968 | 44,719 |
| Automated tests | 501 | 6,002 |
| Pages in the menu | 9 | 14 |
| Commands | 9 | 13 |
| Checks in the four built-in standards | 47 | 56 |
| Pull requests merged into `main` | 0 | 406 |
| Values equal to those of P6, on 359 test schedules | 63.4% | 99.57% |

The last column was measured on `main` at commit
[f76e1d2](https://github.com/Xerscope/Xerscope/commit/f76e1d2d919b92061c2b9896df359551e892f650), of 24
December at 14:56 UTC. Two rows need a note:

- **Pull requests:** 406 is the count of GitHub. The history also holds 23 pull requests of 29 and 30 October,
  under an earlier numbering. They are not counted.
- **Values equal to P6:** 63.4% is the first comparison, recorded later on 29 October, after a first
  correction of the calculation. The code of [that
  commit](https://github.com/Xerscope/Xerscope/commit/69d6f9929757d14e0e260dbca7f42ec3b2fbd571), run again on
  24 December, gives the same share. [Can you trust the numbers?](#can-you-trust-the-numbers) explains this
  row.

## What the first commit already did

The first commit was a working tool, not an empty project. It already:

- read weekly `.xer` files, the export format of P6, from a folder or uploaded in the browser, and a baseline;
- ran the checks of P6 Check Schedule, DCMA DECM, DCMA 14-Point and Integrity, xerscope's own checks, or a
  standard of your own;
- recalculated the dates and compared them with those stored by P6;
- listed the changes between two updates, and the history of one task;
- drew earned value, milestone trend, percent plan complete and a Gantt chart;
- exported tables for Power BI, and ran on one machine in a container, a sealed package that holds the program
  and all it needs.

The rest of this page is about what the product does now, and what changed since.

## The pages of the app

The menu on the left has six entries ([#409](https://github.com/Xerscope/Xerscope/pull/409),
[#419](https://github.com/Xerscope/Xerscope/pull/419)). The pages of an entry are tabs.

| Menu | Pages | What you read there |
|---|---|---|
| Overview | Overview | when the project finishes, the working days lost since the first update, what to look at first, the score of each standard |
| Schedule | Gantt & WBS, Tasks, Milestone trend | the schedule as a chart, as a list, and the dates of its milestones from update to update |
| Changes | Changelog, Delay analysis | every difference between two updates, and what moved the finish date |
| Progress | Earned value, PPC & progress, Site items | the work done against the plan, the weekly commitments, the open items of a site list |
| Quality | Schedule health, Audit, Messages | the checks, who each check counts, and what reading the files said |
| Reports | Export for Power BI, Debug | tables for Power BI, and what xerscope read and decided |

On a server, readers choose among the files of the server: they can't upload schedules, and the Debug page is
hidden unless the administrator shows it.

## For planners

### Reading P6 files and baselines

An *update* is one export of the schedule. Its *status date*, which P6 calls the data date, separates the work
done from the work to come. A *baseline* is the plan you measure an update against.

- **A doubtful file is refused or reported, not guessed.** A file that is cut short, or that holds the same
  table twice, is refused with the reason ([#132](https://github.com/Xerscope/Xerscope/pull/132),
  [#133](https://github.com/Xerscope/Xerscope/pull/133)). Two files with the same status date are refused
  until you choose one ([#54](https://github.com/Xerscope/Xerscope/pull/54)). Smaller defects are reported and
  the file is read: for example, a cell that can't be read is treated as blank, with a warning
  ([#349](https://github.com/Xerscope/Xerscope/pull/349)). The Messages page lists the warnings of the whole
  series ([#401](https://github.com/Xerscope/Xerscope/pull/401)).
- **Baselines come from P6's XML export too.** P6 Professional [doesn't write
  baselines](https://docs.oracle.com/cd/E80480_01/English/admin/p6_import_guide/190894.htm) in `.xer` files.
  xerscope reads them from an XML export, and finds the one each update names
  ([#138](https://github.com/Xerscope/Xerscope/pull/138),
  [#264](https://github.com/Xerscope/Xerscope/pull/264)). It reads a large XML file through an index instead
  of loading it whole ([#273](https://github.com/Xerscope/Xerscope/pull/273),
  [#280](https://github.com/Xerscope/Xerscope/pull/280)).
- **You choose the baseline of the latest update.** Nothing is chosen for you
  ([#417](https://github.com/Xerscope/Xerscope/pull/417)), except when the person who starts the app names a
  baseline file.
- **An earlier update keeps its own baseline:** the one you picked when it was the latest, for as long as your
  session lasts ([#451](https://github.com/Xerscope/Xerscope/pull/451)), or the one its file names. Without
  either, its figures stay blank.
- **You can compare the baselines before you choose** ([#444](https://github.com/Xerscope/Xerscope/pull/444)).
- **Renumbered tasks can be followed.** If an Activity ID changed since the baseline, xerscope warns you. An
  option, off by default, links the task by its internal P6 identifier
  ([#118](https://github.com/Xerscope/Xerscope/pull/118)).

*Example.* Copy a demo file, delete its second half in a text editor, then run `uv run xerscope check` on the
copy. xerscope answers "incomplete file, no %E end line (still being copied, or cut short)" and calculates
nothing from it.

*Example.* In the baseline window, set **Earned value basis** to **Budgeted · current dates** and turn on
**Compare the baselines before choosing**. The schedule performance index, SPI, of the last update is 0.68 on
the plan of 31 August and 0.93 on the plan of 12 October. The work done is the same: only the plan differs.

### Recalculation compared with P6

P6 computes the dates of a schedule when you press F9. This calculation is the critical path method, CPM.
xerscope does it again from the file, with its own engine, then compares each date and each float with those
P6 stored. *Float* is the time a task can slip before it moves something else. A gap means that the file
changed after the last F9, or that xerscope doesn't reproduce one of P6's rules.

- **The rules were corrected against results of P6.** The first commit already applied expected finish dates,
  mandatory dates, second constraints and the calendars of resources. Schedules calculated by P6 showed where
  it applied them wrongly ([#2](https://github.com/Xerscope/Xerscope/pull/2),
  [#303](https://github.com/Xerscope/Xerscope/pull/303),
  [#323](https://github.com/Xerscope/Xerscope/pull/323),
  [#327](https://github.com/Xerscope/Xerscope/pull/327),
  [#328](https://github.com/Xerscope/Xerscope/pull/328),
  [#329](https://github.com/Xerscope/Xerscope/pull/329)).
- **You see which relationships drive.** A relationship is *driving* when it sets the date of the task that
  follows ([#352](https://github.com/Xerscope/Xerscope/pull/352)).
- **You see where a gap starts.** The Debug page names the tasks where the recalculation first departs from
  the file ([#326](https://github.com/Xerscope/Xerscope/pull/326)).
- **The recalculation is faster.** On a public schedule of 4,217 activities, one change halved the time of a
  recalculation, from about 1.0 to 0.5 seconds on the machine used to check this page
  ([#346](https://github.com/Xerscope/Xerscope/pull/346)).

*Example.* Run `uv run xerscope recalc data/sample/PRJ-ALPHA_2026-10-19.xer`. The 22 open tasks have the same
six values in the file and in the recalculation: early dates, late dates, total float and free float. This
shows how to read the result. It proves nothing about P6, because xerscope wrote the demo dates itself.

### Schedule checks

A *standard* is a list of checks, each with a target. Four are built in: P6 Check Schedule, the 14-Point
assessment and the DECM metrics of the DCMA (the US Defense Contract Management Agency), and Integrity,
xerscope's own checks on the coherence of the file. You can also write your own.

- **You see who is counted.** For each check, the Audit page shows the starting set of tasks, each exclusion
  and the tasks at fault. You can try another threshold and read the rule
  ([#59](https://github.com/Xerscope/Xerscope/pull/59), [#68](https://github.com/Xerscope/Xerscope/pull/68)).
- **You can compare with P6's own report.** On Schedule health, type the counts of a P6 Check Schedule report,
  and xerscope shows the checks that differ ([#62](https://github.com/Xerscope/Xerscope/pull/62)).
- **Integrity went from 3 to 8 checks** ([#64](https://github.com/Xerscope/Xerscope/pull/64)). The first one
  recalculates the schedule and counts the tasks whose dates or total float differ from the file. Others look
  for loops of relationships, or actual dates later than the status date.
- **The critical path test** adds 600 working days to a task of the longest path and looks at whether the
  finish date follows. When float or a calendar takes part of the delay, the result now says so
  ([#199](https://github.com/Xerscope/Xerscope/pull/199)).
- **Each standard has a score:** the share of its criteria that pass, among those that give a pass or a fail
  ([#112](https://github.com/Xerscope/Xerscope/pull/112),
  [#324](https://github.com/Xerscope/Xerscope/pull/324)).
- **The DCMA checks were read again against its published guide**, PAM 200.1, and several counts were
  corrected ([#107](https://github.com/Xerscope/Xerscope/pull/107),
  [#163](https://github.com/Xerscope/Xerscope/pull/163)).
- **A company standard can go further**, with more rules
  ([#319](https://github.com/Xerscope/Xerscope/pull/319)). On a server, its file sits in the same folder as
  the exports ([#321](https://github.com/Xerscope/Xerscope/pull/321)).
- **Time lost has one sign.** A date that goes later reads as a negative number of working days, as in P6
  ([#203](https://github.com/Xerscope/Xerscope/pull/203),
  [#207](https://github.com/Xerscope/Xerscope/pull/207),
  [#208](https://github.com/Xerscope/Xerscope/pull/208)).

*Example.* Run `uv run xerscope check data/sample/PRJ-ALPHA_2026-10-19.xer`. The P6 check "Negative Float"
finds 13 tasks out of 22. Its target is under 1%, so it fails.

### Earned value and progress

*Earned value* turns progress into hours. The planned value, PV, is what the baseline asked for at the status
date. The earned value, EV, is what the work done is worth. SPI is EV divided by PV: under 1.00, less was done
than planned. The page also draws PV, EV and the actual hours over time (the S-curve), and gives the hours
expected at the end (EAC) and the number of finished tasks against the number the baseline planned (BEI).

- **SPI over the last four weeks** reads the recent pace. It compares the updates with each other and needs no
  separate baseline ([#310](https://github.com/Xerscope/Xerscope/pull/310),
  [#431](https://github.com/Xerscope/Xerscope/pull/431)).
- **The delay reads as a date.** *Earned Schedule* finds the day on which the plan had asked for the work done
  today ([#308](https://github.com/Xerscope/Xerscope/pull/308)). A second method does it task by task and
  names the most delayed and the most advanced one ([#423](https://github.com/Xerscope/Xerscope/pull/423)).
- **You see when the project ends at the current pace**, beside the finish date of P6
  ([#425](https://github.com/Xerscope/Xerscope/pull/425)), and the pace it would take to hold the planned
  finish (TSPI, [#310](https://github.com/Xerscope/Xerscope/pull/310)).
- **A new baseline doesn't hide the past.** xerscope shows what the new plan moved, and which part of the
  project carries the gap ([#425](https://github.com/Xerscope/Xerscope/pull/425)).
- **SPI and the four-week SPI have a confidence:** the share of the hours on tasks that did not change since
  the plan ([#439](https://github.com/Xerscope/Xerscope/pull/439)).
- **Percent plan complete, PPC,** is the share of the week's commitments that were kept. A *commitment* is a
  start or a finish that last week's update had planned for this week. PPC is given for starts, for finishes
  and for both together ([#161](https://github.com/Xerscope/Xerscope/pull/161)).
- **Planning ahead is measured too** ([#336](https://github.com/Xerscope/Xerscope/pull/336)). xerscope looks
  at the plan of 1, 2, 4 or 8 updates earlier. How many of the week's commitments did it already hold? And how
  many of the starts and finishes that it had placed in the week happened?
- **Milestones** are followed from update to update on one chart, there since the first commit and now drawn
  over the whole project ([#66](https://github.com/Xerscope/Xerscope/pull/66)). The gap with the baseline, and
  with the baseline before it, is beside them ([#425](https://github.com/Xerscope/Xerscope/pull/425)).

*Example.* On 19 October, the plan of 31 August asked for 2,480 hours and the work done is worth 1,688: SPI is
0.68. The plan had asked for that much on 8 October, so the project is 11 calendar days behind. Over the last
four weeks, SPI is 0.70. On the PPC & progress page, 2 commitments out of 3 were kept in the last week: PPC is
67%.

### Changes and delay analysis

The Changelog page lists every difference between two updates: tasks added or deleted, durations,
relationships, constraints, dates, float. It now also reads the definitions of the calendars and the
scheduling options, and names the durations cut before the work starts
([#320](https://github.com/Xerscope/Xerscope/pull/320)).

When the finish date moves, two causes are mixed: the work went slower than planned, or someone changed the
plan. The Delay analysis page separates them, week by week.

- **Progress or replanning.** xerscope puts the week's progress in the earlier update and recalculates. That
  gives the days lost by progress. The rest comes from changes to the plan. This is the "half-step" of method
  MIP 3.4 in Recommended Practice 29R-03 of AACE, an association for cost engineering
  ([#320](https://github.com/Xerscope/Xerscope/pull/320)).
- **The longest path of each update:** the chain of tasks that sets the finish date, with the tasks that
  entered it and left it ([#326](https://github.com/Xerscope/Xerscope/pull/326)), and the commitments kept or
  missed on it ([#332](https://github.com/Xerscope/Xerscope/pull/332)).
- **The days lost by progress, by trade or by area**, when your P6 tasks carry such a code
  ([#404](https://github.com/Xerscope/Xerscope/pull/404)). No published method was found for this split: it is
  xerscope's own reading.

*Example.* On the Delay analysis page, choose the update of 5 October: the week lost 10 working days, all by
replanning, because the remaining duration of one task went from 60 to 70 days. The week to 19 October lost 2
working days: 7 by progress, and 5 given back by replanning, because a task under way with no Physical %
complete lost remaining duration.

### The Gantt chart and Ask

- **The Gantt chart was redrawn like P6's:** the tree of the work breakdown structure (WBS) on the left, the
  bars on the right ([#28](https://github.com/Xerscope/Xerscope/pull/28)). You can show the longest path, the
  driving relationships or the changed ones ([#409](https://github.com/Xerscope/Xerscope/pull/409),
  [#419](https://github.com/Xerscope/Xerscope/pull/419)).
- **Trace Logic follows the logic from one task.** It opens over the page, with the predecessors on the left
  and the successors on the right, up to six levels each way
  ([#409](https://github.com/Xerscope/Xerscope/pull/409),
  [#419](https://github.com/Xerscope/Xerscope/pull/419)). Under the chart, you read the details of the task
  and its history in every update ([#105](https://github.com/Xerscope/Xerscope/pull/105)).
- **The Tasks page lists the tasks with their details below**, like the Activities view of P6
  ([#360](https://github.com/Xerscope/Xerscope/pull/360)).
- **Ask turns a sentence into filters**, in English or in French. For each word, xerscope lists what it can
  mean in your file, with the number of tasks. You choose, then you apply
  ([#426](https://github.com/Xerscope/Xerscope/pull/426)). Ask uses no language model
  ([#172](https://github.com/Xerscope/Xerscope/pull/172)). It is on the Gantt, Tasks, PPC & progress,
  Changelog, Milestone trend and Schedule health pages ([#429](https://github.com/Xerscope/Xerscope/pull/429),
  [#437](https://github.com/Xerscope/Xerscope/pull/437)).

*Example.* On the Gantt & WBS page, type "critical not started" in **Ask the schedule**. Ask goes from 30
tasks to 18 critical ones, then to the 14 that have not started. "tâches critiques non commencées" gives the
same 14.

### Reports and exports

- **A weekly or monthly report in one file.** The `xerscope report` command writes an HTML page that you can
  open offline: finish date, causes of delay, commitments, milestones, checks
  ([#404](https://github.com/Xerscope/Xerscope/pull/404),
  [#407](https://github.com/Xerscope/Xerscope/pull/407)). Three layouts are built in for the week and three
  for the month. The matching page of the app is out of the menu until its content is settled
  ([#419](https://github.com/Xerscope/Xerscope/pull/419)).
- **Tables for Power BI:** the updates, tasks, relationships and resource assignments of the whole series,
  from the Export for Power BI page or the `xerscope export` command.
- **Downloads from the app are anonymised by default.** Names and codes are replaced before the file leaves
  the app, and you can turn this off ([#37](https://github.com/Xerscope/Xerscope/pull/37),
  [#56](https://github.com/Xerscope/Xerscope/pull/56)). You can also download an anonymised copy of the `.xer`
  files. The tables and the reports that the command line writes keep the real names.
- **Site records beside the schedule.** The Site items page reads a list exported from Dalux, a tool for site
  records. It shows the tasks declared finished while items stay open, and the items open for more than 14
  days on the longest path ([#404](https://github.com/Xerscope/Xerscope/pull/404)). It has not been tried on a
  real export yet.

*Example.* Run `uv run xerscope report data/sample --layout monthly --month 2026-10 --out october.html`. The
report says that the finish moved by 13 working days: 12 by progress and 1 by replanning. It also says that 5
commitments out of 8 were kept.

### On the command line

The 13 commands work without the app. Beside those already named, `changelog` compares two files, `pv-compare`
compares PV and EV with an export of P6, task by task ([#120](https://github.com/Xerscope/Xerscope/pull/120)),
`crosscheck` compares xerscope with MPXJ, another tool that reads and calculates schedules, `dalux` reads a
site list, and `lexicon` holds the trade words that Ask reads as one
([#141](https://github.com/Xerscope/Xerscope/pull/141)). The `check` command can also compare its counts with
a P6 report (`--expect`) and write the tasks it found (`--flagged`). The user guide lists [every
command](user-guide.md#command-line).

### Reading comfort

The look of the app was redone in December, in a light and a dark theme
([#409](https://github.com/Xerscope/Xerscope/pull/409),
[#419](https://github.com/Xerscope/Xerscope/pull/419)). It follows your system, or the choice you make in its
menu ([#52](https://github.com/Xerscope/Xerscope/pull/52)). Charts and tables carry a "How to read" note with
the source of the method ([#340](https://github.com/Xerscope/Xerscope/pull/340)). In December, the menu was
corrected on phones ([#440](https://github.com/Xerscope/Xerscope/pull/440)), and so were the labels of the
charts ([#447](https://github.com/Xerscope/Xerscope/pull/447)). On screens scaled at 300%, the file windows
([#430](https://github.com/Xerscope/Xerscope/pull/430)) and the Gantt chart
([#443](https://github.com/Xerscope/Xerscope/pull/443)) were made to fit.

## For IT teams

### Hosting

You can run xerscope in two ways:

- **On one machine**, with uv or with Docker. The app answers on that machine only and has no sign-in, as in
  the first commit.
- **For a team, on a Linux server** ([#418](https://github.com/Xerscope/Xerscope/pull/418)). The server needs
  a 64-bit Intel or AMD processor (x86-64), Docker with its Compose plugin, which starts several containers
  together, and a Tailscale account. Readers install nothing.

On a server, no port is opened. Visitors come through Tailscale Funnel, a service that publishes a web
address, then through Caddy, a web server ([decision
record](adr/0025-remote-access-tailscale-funnel-and-caddy.md)). Pocket ID holds the readers' accounts and
oauth2-proxy their sessions ([decision record](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md)).

The exports are mounted read-only. What a reader loads is kept in memory for the session, not shared with
other sessions ([#17](https://github.com/Xerscope/Xerscope/pull/17)). Containers have limits on memory and
processes ([#12](https://github.com/Xerscope/Xerscope/pull/12),
[#421](https://github.com/Xerscope/Xerscope/pull/421)).

*Example.* In the server setup, the container that runs the app has no route to the internet.

### Sign-in on the server

- **Each reader has a passkey:** a key kept by their device, in place of a password. A session lasts 8 hours
  at most, or 30 minutes without activity ([#380](https://github.com/Xerscope/Xerscope/pull/380)).
- **A reader sees where they are signed in.** The My sessions page lists their sessions and ends the others
  ([#380](https://github.com/Xerscope/Xerscope/pull/380)). Signing out ends every open tab
  ([#421](https://github.com/Xerscope/Xerscope/pull/421)).
- **The app checks the reader's identity itself.** It verifies the signature of the sign-in token and doesn't
  trust a name sent by another service ([#436](https://github.com/Xerscope/Xerscope/pull/436),
  [#448](https://github.com/Xerscope/Xerscope/pull/448)).
- **An automated run signs in with a passkey**, in a real browser, when a change touches the app or its
  hosting ([#428](https://github.com/Xerscope/Xerscope/pull/428)). The run uses the services of the server
  setup, except Tailscale: a stand-in takes its place.

### Security

- **Tailscale carries the visitor's traffic without reading it.** The encrypted connection ends in Caddy, on your
  server, and only in TLS 1.3 ([#450](https://github.com/Xerscope/Xerscope/pull/450)). A real server still
  has to show that the first certificate is issued through Tailscale Funnel.
- **Published images are tested first.** An *image* is the file a container starts from. It is published only
  after the test jobs have passed. It carries the list of its components and a record of how it was built, and
  it is scanned every day ([#171](https://github.com/Xerscope/Xerscope/pull/171)).
- **The scans keep no list of exceptions.** A high or critical flaw that has a fix stops the publication until
  the fix is in ([#392](https://github.com/Xerscope/Xerscope/pull/392),
  [#402](https://github.com/Xerscope/Xerscope/pull/402)).
- **There is a time to fix:** 7 days for a critical flaw, 3 if it is already exploited
  ([#438](https://github.com/Xerscope/Xerscope/pull/438)), and 14 days for a high one.
  [SECURITY.md](../SECURITY.md) gives the others.
- **The text of a schedule is never trusted.** A task name can't add a link or code to a page
  ([#428](https://github.com/Xerscope/Xerscope/pull/428)). On a server, the browser may load content from the
  site only ([#396](https://github.com/Xerscope/Xerscope/pull/396)).
- **Logs can go to a second machine**, which keeps them for 90 days and sends an email after five failed
  sign-ins close together. This part is optional and needs an email service
  ([#441](https://github.com/Xerscope/Xerscope/pull/441)).

*Example.* On a server, a visitor who sends more than 300 requests in a minute is refused until the count goes
down ([#134](https://github.com/Xerscope/Xerscope/pull/134)).

For the details, read the [IT deployment guide](it-deployment-guide.md) and the [security
reference](security.md).

### Licence

On 18 November 2026, the licence changed from Apache 2.0 to "all rights reserved"
([#286](https://github.com/Xerscope/Xerscope/pull/286)). Ask the copyright holder before you use, copy or
change the code.

## Can you trust the numbers?

### What was compared with an outside source

| What | Compared with | Result |
|---|---|---|
| Dates and floats | 359 made-up schedules calculated by P6 Professional 23.12.1, published by another project | 54,492 values out of 54,726 are equal: 99.57% ([#329](https://github.com/Xerscope/Xerscope/pull/329)) |
| Dates and floats | four public P6 exports, from P6 5.0 to 25.12, with no work started | all 26,100 values are equal, to the minute |
| Driving relationships | the dates P6 wrote on 7,742 relationships | all agree ([#352](https://github.com/Xerscope/Xerscope/pull/352)) |
| P6 Check Schedule | one report of P6 Professional 26.8 on a made-up project of 14 tasks | every count and every list agree ([#80](https://github.com/Xerscope/Xerscope/pull/80)) |
| Dates and floats | MPXJ, another scheduling engine | equal outside a list of named cases ([cpm.md](cpm.md#validation)) |

These comparisons are automated tests, run on each pull request and each change of `main`. The 359 schedules
come in 30 sets: a test records the share reached on each set, and fails if one goes down
([#193](https://github.com/Xerscope/Xerscope/pull/193)). The rows of the WBS that sum up their tasks (200
rows, 1,200 values) are not compared, because xerscope doesn't schedule them.

### How the code is tested

- **Examples counted by hand** give the expected values where no outside source exists.
- **Random schedules** check rules that must always hold. For example, a list of tasks in another order must
  give the same results ([#197](https://github.com/Xerscope/Xerscope/pull/197)). When the network of tasks is
  damaged on purpose, the engine must calculate it or refuse it by name
  ([#196](https://github.com/Xerscope/Xerscope/pull/196)).
- **Damaged files** must be refused with a clear message, never stop the app
  ([#132](https://github.com/Xerscope/Xerscope/pull/132),
  [#211](https://github.com/Xerscope/Xerscope/pull/211)).
- **Errors are planted on purpose** in three modules, to measure how many the tests catch
  ([#201](https://github.com/Xerscope/Xerscope/pull/201),
  [#202](https://github.com/Xerscope/Xerscope/pull/202)).
- **The pages are opened in a browser** to look for accessibility defects
  ([#214](https://github.com/Xerscope/Xerscope/pull/214)).

### What is not established

- **P6 Professional 24:** no output of this version was available. Versions 23.12 and 25.12 were.
- **P6 Professional 26.8:** its check report and its dates were compared on one project of 14 tasks only. The
  calculation rules drawn from version 23.12 were not measured on it.
- **The 359 schedules are made up, by one generator.** A situation that it never draws is not tested. Of the
  234 values that differ, 189 are late dates and total floats.
- **DECM:** no result from another tool confirms who is counted in each metric.
- **Baseline dates:** which dates of a separate baseline P6 reads, under each of its earned value options, was
  not confirmed in P6.
- **The two weekly runs**, planted errors and accessibility, failed on `main` each time they ended from 23
  November to 21 December. Started by hand on the December work, late on 21 December, both passed, the
  accessibility run after a first failure. That work is now in `main`, with later changes, and they have not
  run on `main` since.
- **The server setup:** the automated tests replace the outside services. They don't cover a real Tailscale
  network, nor two real machines for the logs.
- **macOS and Python 3.12:** no automated test runs on them. On Windows, the tests don't open the app in a
  browser.

The best proof is your own schedule. Export a file just after F9, then run `uv run xerscope recalc` on it.

## Month by month

### October 2026

From 29 October, 9 pull requests merged, and 23 more under the earlier numbering.

- 29 October: first commit, then the first comparison with the schedules calculated by P6: 63.4% of equal
  values.
- 30 October: corrections raise this share to 89% ([#2](https://github.com/Xerscope/Xerscope/pull/2)), and the
  server setup becomes a single one ([#4](https://github.com/Xerscope/Xerscope/pull/4)).

### November 2026

341 pull requests merged.

- 2 to 8 November: the Gantt chart redrawn ([#28](https://github.com/Xerscope/Xerscope/pull/28)), anonymised
  downloads ([#37](https://github.com/Xerscope/Xerscope/pull/37)), the Audit page
  ([#59](https://github.com/Xerscope/Xerscope/pull/59)), the P6 26.8 report
  ([#80](https://github.com/Xerscope/Xerscope/pull/80)), baselines from XML
  ([#138](https://github.com/Xerscope/Xerscope/pull/138)) and the first version of Ask
  ([#141](https://github.com/Xerscope/Xerscope/pull/141)).
- 9 to 17 November: images published only after the tests
  ([#171](https://github.com/Xerscope/Xerscope/pull/171)), many new tests
  ([#194](https://github.com/Xerscope/Xerscope/pull/194) to
  [#197](https://github.com/Xerscope/Xerscope/pull/197)), and long functions cut into named steps, so that the
  code is easier to read ([#226](https://github.com/Xerscope/Xerscope/pull/226) to
  [#275](https://github.com/Xerscope/Xerscope/pull/275)).
- 18 to 22 November: the licence ([#286](https://github.com/Xerscope/Xerscope/pull/286)), Earned Schedule
  ([#308](https://github.com/Xerscope/Xerscope/pull/308)), delay analysis
  ([#320](https://github.com/Xerscope/Xerscope/pull/320)), and 99.57% of values equal to P6
  ([#329](https://github.com/Xerscope/Xerscope/pull/329)).
- 23 to 30 November: driving relationships ([#352](https://github.com/Xerscope/Xerscope/pull/352)), the Tasks
  page ([#360](https://github.com/Xerscope/Xerscope/pull/360)) and passkeys
  ([#380](https://github.com/Xerscope/Xerscope/pull/380)).

### December 2026

56 pull requests merged up to 24 December, 14:56 UTC.

- 2 to 9 December: the sign-in service, corrected after a first installation
  ([#386](https://github.com/Xerscope/Xerscope/pull/386),
  [#394](https://github.com/Xerscope/Xerscope/pull/394)), and image scans without exceptions
  ([#392](https://github.com/Xerscope/Xerscope/pull/392)).
- 22 December: reports and site records ([#404](https://github.com/Xerscope/Xerscope/pull/404)), the monthly
  report ([#407](https://github.com/Xerscope/Xerscope/pull/407)), then the visual redesign, with a new menu, a
  new Gantt chart and Trace Logic ([#409](https://github.com/Xerscope/Xerscope/pull/409)).
- 23 December: each update on its own baseline ([#417](https://github.com/Xerscope/Xerscope/pull/417)),
  hosting on a Linux server ([#418](https://github.com/Xerscope/Xerscope/pull/418)), and Ask as a choice of
  filters ([#426](https://github.com/Xerscope/Xerscope/pull/426)).
- 24 December: identity checked by the app ([#436](https://github.com/Xerscope/Xerscope/pull/436)), confidence
  in SPI ([#439](https://github.com/Xerscope/Xerscope/pull/439)), logs on a second machine
  ([#441](https://github.com/Xerscope/Xerscope/pull/441)), the comparison of baselines
  ([#444](https://github.com/Xerscope/Xerscope/pull/444)) and baselines kept from one update to the next
  ([#451](https://github.com/Xerscope/Xerscope/pull/451)). After that count, at 15:20 UTC: the visitor's encrypted
  connection ends in Caddy ([#450](https://github.com/Xerscope/Xerscope/pull/450)).

## What is not done yet

- **Version 1.0.** The first version to be published will be a release candidate, `v1.0.0-rc.1`: a version
  offered for a last check. After it, only fixes, security updates and documentation go in until 1.0.0. The
  pull request that prepares it is open ([#414](https://github.com/Xerscope/Xerscope/pull/414)).
- **Not in the product:** time impact analysis (the effect of one event on the finish date), resource
  levelling, multiple float paths, resource curves, and actual costs. Work is measured in hours first. P6's
  budgeted costs show on request ([#89](https://github.com/Xerscope/Xerscope/pull/89)).
- **Language:** the pages of the app are in English. Ask reads French, and the user guide exists in both
  languages.

The known gaps are written in four places: the [backlog](backlog.md), the [limits of the user
guide](user-guide.md#limits), what the [calculation doesn't model](cpm.md#not-modelled), and the [known gaps
of the hosting](it-deployment-guide.md#known-gaps-and-residual-risks).
