# Evidence of the engine's rules

Where each rule of the recalculation (`analysis/schedule/cpm/`) was read. The method itself is in
[cpm.md](cpm.md); the code states the rule and names the section below.

How to read an entry:

- **H8-03 A1240**: activity A1240 of case H8-03 of the held-out corpus, scheduled by P6 Professional 23.12.1
  (`tests/test_p6_heldout.py`).
- **ZZ-CPP-RD2F**, **h3-situations X8**: a public probe, a schedule made to ask P6 one question.
- **Hotel**, **xerlock**: a pinned third-party file (`tests/reference/sources.py`).
- Every P6 value is from 23.12.1. P6 26.8 is not measured, unless the entry says so.
- *Observed, not explained*: P6 does it, no Oracle page says why.

## Forward pass (`passes/forward.py`)

### Data date and resume date

Remaining work starts at the data date or later; suspended work on its resume date (H8-07 A1020).

### Mandatory Start

The date, whatever the logic, in both passes, except that work not started never starts before the data date: the
early dates move to it, the late dates stay (H3-04 A1100, H2-06 A1130). The expected finish of a milestone still
counts: it sits at the later of that date and the Mandatory Start (17 milestones of the corpus;
`tests/test_cpm_milestone_mandatory_start.py`).

### Mandatory Finish

The finish at the date, the start a duration before. Work its resources place takes the start only, and its
assignments run on from it: probe xf-mandatory Q2 (early finish a day after the date), H28-04 A1100 (a day
before).

### Second constraint

On work not started, a Mandatory Start / Finish in the second slot is scheduled as a Start On / Finish On and pins
nothing.

- Late side: probes xf-mandatory Q9, Q10 (it caps as an "On or Before" does).
- Early side, Mandatory Finish: the same probes (the early finish is the date).
- Early side, Mandatory Start: H29-01 A1300, H24-05 A1350 (the early start is the date).
- Beside a mandatory date in the first slot, the early dates take the later of the two: H24-05 A1350, H24-04 A1210,
  H23-02 A1230 (`tests/test_cpm_second_constraint.py`).
- Work under way keeps the type as written: no mandatory date bounds its late dates (H28-03 A1410).

### Constraint on the end a milestone does not have

A finish constraint on a start milestone, or a start constraint on a finish milestone, is ignored (H6-03 A1130).

### Progress Override

Work under way has an actual start: FS / SS predecessors no longer bound it, FF / SF ones still bound its finish
(H1-11 A1040). A link to a project missing from the file is not one of its links and still holds it (H8-08 A1020,
H10-12 A1130, H15-09 A1110).

### Expected finish and finish constraints

An expected finish in force on work not started drops the early side of a Finish On and of a Finish On or After:
probes oc-edges-xc N5, N7, xf-mandatory M7. Their late side stays in the backward pass.

### How a date is written

- Work starts at an opening and ends at a close; a finish bound off working time moves to the next opening (Hotel
  HCSWB3Z2190: 08:00 after a holiday, not 16:00 before it).
- A start milestone sits at an opening (xerlock MS-020: 08:00 the next morning).
- A finish milestone stays on its bound when it is working time or the edge of a period (16:00, right after its
  predecessor), else it moves to the next opening.

## Expected finish (`passes/expected_finish.py`)

### Expected finish

The early finish is the expected finish, or the early start when the date is before it: H1-02 A1170, H4-10 A1040,
H24-07 A1210. A date off working time, or on an opening, closes the period before it (P6 26.x exports: 31 December
in a break gives 24 December 17:00; 08:00 gives 17:00 the day before).

### Early expected finish

Before the early start, it brings the remaining duration to 0: P6 23.12, 94 of 94 cases of the corpus. From version 26
the stored remaining duration stays and the date is ignored: exports of 26.5 and 26.8, 112 cases over 14 updates.
Versions 24 and 25 are not verified.

### File duration kept

With an FF / SF predecessor, once the finish falls before such a bound or before the early start: when no FS / SS
predecessor is in force, or when the start placed back from the bound already passes the early start. Source:
changelog v2.9.52 of cpp-cpm-engine, a written account of P6 23.12.1.

On Resource Dependent work, an FF / SF bound later on the clock than both the expected finish and the early start wins
even when no working time separates them: one activity, H24-01 A1170.

### Expected finish without working time

Work with an assignment ignores an expected finish that leaves no working time after its start, in every version.
Source: changelog v2.9.53 of cpp-cpm-engine, commit 3646369, a written account of P6 23.12.1 measurements whose rows
are not published.

### Milestone with an expected finish

Not started, it sits at the later of its logic and the date, written like any milestone date: H23-09 A1200,
H26-08 A1390, H28-11 A1330, H26-11 A1370; probes h3-situations X8, X9 (Sunday 17:00 gives Monday 08:00), X11
(08:00 kept).

## Lags (`network/lags.py`)

### SS lag from the early start

The lag not yet elapsed counts from the start of the remaining work, SF links included (H1-08 A1240). With the option
on Actual Start, an SF link out of work under way stays on the remaining start: probes ZZ-CPP-SPLR, -SPLN S5.

### SS lag under Progress Override

The lag is measured from the data date, not from the predecessor's remaining start on its own calendar: H17-10 A1270
(the successor is at the data date, the predecessor's remaining start is the next working day).

### Lead from started work

A lead has nothing left to count: the successor starts no earlier than the remaining work (H5-07 A1140, H24-05 A1150
and A1440, probe ZZ-CPP-H3S-RE). Going back, it no longer pulls the predecessor earlier (as MPXJ).

### Suspended predecessor

The time a predecessor sat suspended is not elapsed lag for the early dates, nor for the free float: probes
ZZ-CPP-SPLR, -SPLO, -SPLN (S8, P1); H13-03 A1200, H27-07 A1240. The backward pass counts it as elapsed: H13-03 A1130,
H13-10 A1200.

### Logic through finished work (Retained Logic)

A finished activity passes on the date its own predecessors still impose, plus the part of a positive lag not yet
elapsed. An SS link under "lag from Actual Start" binds from the actual start and passes nothing, into finished work
too: probe P11 of h6-situations, H17-05 A1210. Going back, it passes the late date its successors give, less the
FS / FF lag in full (H1-08 A1020; MPXJ drops it) or the part of the SS / SF lag left (H6-07 A1030); between two finished
activities only the date passes (H1-08 A1050). The rest follows MPXJ's PrimaveraScheduler (its issue #972, checked
there against P6 schedules).

## Resource work (`passes/resource_work.py`, `resource_placement.py`)

### Early placement

- The bound is taken on the activity's own calendar: H8-03 A1240 (data date 00:00, activity Monday to Thursday from
  07:00, resource every day from 06:00: it starts at 07:00).
- Each assignment runs forward from the activity's start; a finish bound is met, not tight: H10-02 A1360 (an FF bound
  on Friday 18:00, a resource Monday to Saturday 08:00-16:00: Friday 08:00-16:00).
- Each assignment opens at its own calendar's first working time at or after the activity's start: a resource that opens
  later, or has that day off, starts the work later (H24-03 A1150, H24-10 A1160).
- An expected finish sizes the work on the resource's calendar: H26-11 A1090 (35.5 h from Tuesday 06:00, then run from
  the activity's Tuesday 07:00 to Friday 06:30). One before the placement keeps the file's duration: H14-05 A1040.

### Finish bound on resource work

The start an FF or SF bound gives: probes ZZ-CPP-RD2F, -RDSF, -RSRC, -KD; H9-09 A1230, H10-04 A1040, H27-08 A1260.

### Assignment with no work left

It sits where its resource opens. A finish bound moves it to its next opening after the bound only when no assignment
has work left: H13-06 A1230; H12-01 A1200 keeps its Monday.

### Assignment without a rate

It lasts the working time between its own remaining start and finish, and its lag runs as the lag of a link does: 181
assignments of the corpus after P6's import, for example H25-09 A1480; probes zero-units. Not measured: no remaining
dates, or a resource without a calendar.

### Second placement

P6 places the work again from the activity calendar's next opening, shows that placement and measures float on it,
work under way too (H8-11 A1040). Under an expected finish, work not started keeps no first placement: its successors
follow the second (H20-03 A1060, H23-12 A1230).

### Finish constraint on resource work

Compared by start: probes ZZ-CPP-QD1, -RD1; H28-09 A1220.

### Late placement

The limits are taken on the activity's calendar first (H10-04 A1220: a successor's late start on Tuesday 08:00 is Monday
16:00 on a Monday to Saturday 08:00-16:00 activity, and the 24 h resource runs back from there), then each assignment on
its resource's (H9-08 A1230: the resource's holiday moves it).

### Start constraint on resource work

A Mandatory Start, a Start On or a Start On or Before pins a late finish: H16-04 A1320, H24-10 A1130; probes QE4, RE1,
MX1. *Observed, not explained.*

### Late start bound on resource work

The bound of an SS or SF link, or of a start constraint, in `place_backward`.

- It binds only where the activity's late start does not already meet it, even when one assignment's own late start is
  later: probe ZZ-CPP-RD2S; H12-11 A1160.
- One that moves no assignment's finish leaves them placed as with no bound: probe ZZ-CPP-ZLB B1, B2.
- It applies on the assignment's calendar at its next opening at or after it: probe ZZ-CPP-SSNA; H13-09 A1130.
- With work, a finish past the activity calendar's close falls back to it: probe ZZ-CPP-RDSF B3.
- With no work but a lag, the assignment lands its lag after the bound and gives the earlier of the bound and its lag
  back from there: probes ZZ-CPP-ZLA, -ZBS; H23-08 A1340, H24-12 A1180.

### Common late finish

Where a bound binds and there are two or more assignments, all run back from the latest finish it gives: probes
ZZ-CPP-RDSF B1, B2, B5; H9-08 A1050.

- One with no work and no lag sits at its last working time at or before it: probe ZZ-CPP-ZRA; H24-09 A1260.
- One with no work and a lag that took the bound sits there too and gives the earlier of the bound and its lag back:
  probe ZZ-CPP-ZLB B4; H25-02 A1460, H25-08 A1220.

### How a late start of resource work is written

The start bound is shown where no working time of the activity calendar separates it from the late start the
assignments give: probes ZZ-CPP-SBNA, -SBNC; H15-10 A1070.

## Backward pass (`passes/backward.py`)

### Project end

No late finish comes after it: H1-08 A1170 (latest early finish), H3-08 A1290 and H4-04 A1260 (Must Finish By). It caps a
mandatory date too, and the float goes negative: probes ZZ-CPP-MSNP, -MSNR; H12-09 A1330, H28-12 A1200.

### Open ends

With "Make open-ended activities critical", the late finish of work without a successor is its early finish, never past
the Must Finish By (H25-05 A1380); for finished work, the date it carries (probe E1 of oc-edges-xc-2026-10-18;
H26-09 A1200). Work whose successors hold nothing (finished, a WBS summary) is not open-ended (H27-04 A1390).

### Started successor under Progress Override

A link to its start gives no late date, a link to its finish does (H5-06 A1030 against H3-03 A1030).

### Tighter second constraint

Beside a mandatory date, it still holds: H23-08 A1220 (Finish On or Before four days before the Mandatory Finish). Under a
Mandatory Start, so does a finish date in the second slot: H26-08 A1280. Not measured: a start date in the second slot
under a Mandatory Finish; it bounds nothing here.

### Mandatory Finish with an expected finish

The date no longer pins, it only limits: probes xf-mandatory M1, M3, M9, M11, F3; H29-02 A1160, H29-05 A1110, H29-11 A1230,
H25-05 A1150 (resource work), H23-07 A1250 (finish milestone), H25-02 A1240 (an FF bound later than the expected finish).
Not measured: an expected finish after the date on a milestone, a start milestone, a second constraint.

### Constraints on work under way

- No mandatory date in the backward pass: probes oc-edges-xc U3, U6; H3-02 A1050, H8-06 A1010.
- A Start On or Before, a Mandatory Start or a Mandatory Finish in either slot removes both constraints: probes
  h1-situations P7, P10, P14, K10, and h27-causes KB1 to KB5 (KB6 and KB7, each alone). Beside a Start On or After or a
  Start On, a Finish On or Before holds: P8, P9. Not measured: a Finish On beside a Mandatory Finish; it is dropped here.

### How a late date is written

- A limit on the start is written where it stands, or at the close before it: H3-02 A1240 (Friday 17:00, not Monday 07:00).
  Where an FS / FF successor gives the same late finish, the start is the opening counted back from it: probes
  h3-situations T, TF. A finish from the project end or from a constraint keeps the close: TP, TC C1, C2.
- A start milestone stays on its limit or moves back to working time (Hotel HCMEB4000: 16:00; xerlock MS-020: 08:00).
- Work with nothing left sits at a close, though its early dates sit at an opening (P6 24 export).

## Float (`passes/floats.py`)

### No free float

- An expected finish, whether or not it sets the duration: 707 of 707 activities of the corpus (H1-08 A1090,
  H5-01 A1120). *Observed, not explained.*
- Work not started whose first constraint is mandatory: 508 of 508, and 76 of 76 probes (oc-edges-xc E14). *Observed, not
  explained.*
- As Late As Possible, even where the move stops short of its successors, except on multiple float paths: probes ZZ-CPP-AFF,
  -HSM, -KEA, -KF2, -KF3; H23-02 A1220, H28-10 A1140. The paths themselves: rule FK of the probes key-activity-2026-10-20.

### Free float under Progress Override

Work under way runs past the links from its own start and past finished successors: H2-05 A1030, H2-04 A1110. H4-08 A1010,
H12-07 A1120 and H17-04 A1040, once counter-examples, agree (docs/backlog.md).

### Start float

`FT_Start` and `FT_Total` only come from imported files; P6 keeps the code and runs the start float to the late finish less
the work: probes round21-2026-10-21, H27 to H30
(`test_float_type_codes_read_as_p6_does`). So does resource work under way under Progress Override, but not under
`FT_SS`: probes ZZ-CPP-RDTF, -FA2; H9-01 A1280, H11-10 A1220, H20-05 A1040. Under Retained Logic it keeps its own late
start: probe ZZ-CPP-RDTR. Only resource work tells the start and the finish float apart.

### Smallest float of a level of effort

Under way under Progress Override, P6 shows its finish float: H22-10 A1180, one activity; changelog v2.10.21 of the corpus.
When it is under way: changelog v2.10.22. *Observed, not explained.*

## As Late As Possible (`passes/as_late_as_possible.py`)

### Work under way

Its remaining work moves too: H27-05 A1170 (3 h left, placed at its late dates).

### Same finish, later start

On resource work the move counts when only the start is later: H29-12 A1150, one activity.

### As Late As Possible on resource work

- A start limit counts as that start plus the working time of the early dates, not the duration stored: probes ZZ-CPP-QC2,
  -QC6, -RC1, -RC3; H28-06 A1230.
- No move without working time before the limit: ALZ; H25-01 A1310.
- With no work left, it runs forward from the limit: QF1, RF1; H28-12 A1080.
- A start off the activity's calendar moves to the next opening: ARU; H23-05 A1060.
- Work that would still start before its start limit is carried to it: probes ZZ-CPP-QB1, -KR1; H27-04 A1220, H28-02 A1410,
  H28-09 A1580. The start float then counts from that limit (H27-04 A1220), less the working time before the move and not the
  duration stored: one activity where the two differ, H30-05 A1550.
- As early dates, work starts at an opening, not at the close a start limit is written at: H6-07 A1010.

## Level of effort (`passes/level_of_effort.py`)

- Each relationship ties one end (Boyle, "constructing LOE activities in P6"): an FF predecessor and an FF successor
  to the same activity give the same finish.
- Free float 0: H8-01 A1160, H10-11 A1210.
- From work under way linked by its start, the early date counts from the data date plus the lag left: H10-01 A1300,
  H12-08 A1290. The late start is never after the late finish: H10-01 A1300.
- An FS successor under way gives its actual start: early, H14-01 A1310, H23-04 A1350; late, also H20-05 A1310. *Observed,
  not explained.*
- Under Progress Override, an SS or SF predecessor under way gives no late date: H15-02 A1370, H14-09 A1320. *Observed, not
  explained.*
- An FS link from a finished start milestone gives the late date it passes back: H10-09 A1150, H8-02 A1250.

## Driving links and the longest path (`driving.py`)

- Past a mandatory date the link does not drive: H10-04 A1310 (Mandatory Finish).
- TASKPRED.aref is the start a link allows, whatever its type: 7,742 links of P6's exports (`tests/test_driving.py`).
- A level of effort is on the path when a link of it drives an activity of the path: P6 20.12 export, SS from the first
  activity, FF into the second.
- Work that ends at the last close before a finish milestone on another calendar is on the path: to test in P6
  (P6 measurement 6.5 of the plan). Oracle states "equal" without saying whether working time counts; until the
  measurement this is the maintainer's reading.
- The backward pass, the open ends and the path run from the finish before the As Late As Possible moves: H16-10.
