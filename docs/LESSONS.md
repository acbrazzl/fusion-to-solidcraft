# Lessons from rebuilding Fusion timelines in SolidCraft

A rebuild can build cleanly, report no error, and still be a different part. Each lesson below
is one way that happened while parametric parts were walked through this pipeline feature by
feature and compared with Fusion's own measurements after every step. Knowing them saves the
slow kind of debugging, where the error is found many steps after the step that caused it.

Each lesson answers four questions: what goes wrong, why it matters, how to spot it, and what
the tool does about it. Where the tool does not handle a case, the lesson says so. All examples
use invented plain shapes: the golden cases in `golden/run_golden.py`, the unit tests in
`tests/`, and the bracket in [`EXAMPLE.md`](EXAMPLE.md).

The lessons fall into four groups: conventions that differ between the two programs, what the
extractor has to record, how to check a rebuild, and how to run long jobs.
[`RUNBOOK.md`](RUNBOOK.md) puts them together into a method.

| # | Lesson | # | Lesson |
|---|---|---|---|
| 1 | [A symmetric distance is per side](#1-a-symmetric-distance-is-per-side) | 16 | [Volume is blind to shape and position](#16-volume-is-blind-to-shape-and-position) |
| 2 | [Where an extrude starts](#2-where-an-extrude-starts) | 17 | [Fix the first divergence first](#17-fix-the-first-divergence-first) |
| 3 | [Matrices: transposed, and in centimeters](#3-matrices-transposed-and-in-centimeters) | 18 | [Never truncate an error](#18-never-truncate-an-error) |
| 4 | [A centroid is a bearing, not a pick](#4-a-centroid-is-a-bearing-not-a-pick) | 19 | [Workarounds announce themselves](#19-workarounds-announce-themselves) |
| 5 | [A draft hinges on its neutral plane](#5-a-draft-hinges-on-its-neutral-plane) | 20 | [Test the instrument on a known answer](#20-test-the-instrument-on-a-known-answer) |
| 6 | [Size order and tangent chains](#6-size-order-and-tangent-chains) | 21 | [An ignored parameter tests nothing](#21-an-ignored-parameter-tests-nothing) |
| 7 | [Pick by geometry, never by index](#7-pick-by-geometry-never-by-index) | 22 | [Your own export is not a reference](#22-your-own-export-is-not-a-reference) |
| 8 | [Never guess a selection](#8-never-guess-a-selection) | 23 | [Test whether a refusal is right](#23-test-whether-a-refusal-is-right) |
| 9 | [Extrudes of a face](#9-extrudes-of-a-face) | 24 | [SolidCraft's kernel is solidcore](#24-solidcrafts-kernel-is-solidcore) |
| 10 | [Engraved and embossed text](#10-engraved-and-embossed-text) | 25 | [Compare against upstream](#25-compare-against-upstream) |
| 11 | [Driving and driven dimensions](#11-driving-and-driven-dimensions) | 26 | [A timeout is a cut-off](#26-a-timeout-is-a-cut-off) |
| 12 | [Dimensions between points](#12-dimensions-between-points) | 27 | [Watch the exit, not a success line](#27-watch-the-exit-not-a-success-line) |
| 13 | [Which solids a feature acts on](#13-which-solids-a-feature-acts-on) | 28 | [A quiet log is not a hang](#28-a-quiet-log-is-not-a-hang) |
| 14 | [Read consumed inputs rolled back](#14-read-consumed-inputs-rolled-back) | 29 | [A queue with verdicts on disk](#29-a-queue-with-verdicts-on-disk) |
| 15 | [Judge each step by what it adds](#15-judge-each-step-by-what-it-adds) | 30 | [Batch changes before a Fusion run](#30-batch-changes-before-a-fusion-run) |

---

## Conventions that differ

The two programs describe some features differently, and the translation has to convert
between them. These lessons are the conventions that cost the most when they were missed.

### 1. A symmetric distance is per side

**What goes wrong.** In Fusion, a symmetric extrude's distance applies to each side unless
"full length" is ticked. SolidCraft's `direction: symmetric` reads its distance as the total.
Sent unchanged, the part is built half as thick.

**Why it matters.** Nothing errors. Every later feature builds on the thin part, so the mistake
looks like many small errors spread down the timeline.

**How to spot it.** The part's extent along the extrusion is half the reference's. The worked
example's mistaken record shows exactly this.

**What the tool does.** The extractor records `symmetric_full_length`. The translator sends
`convention: legacy_per_side` for a per-side distance and a total for a full-length one. When
the flag is missing, it assumes per side (Fusion's default) and lists that as an assumption.
Golden case `SymmetricSlab`.

### 2. Where an extrude starts

**What goes wrong.** An extrude can start at an offset from its sketch plane, or on another
face or plane altogether. It adds the same volume wherever it starts, so a rebuild that ignores
the start builds the right amount of material in the wrong place.

**Why it matters.** A volume check passes. A boss that should stand on a face ends up buried
inside the part, where a join adds nothing at all.

**How to spot it.** Compare the bounding box at every step, not only the volume.

**What the tool does.** The translator sends `start_offset` for an offset start. For a start
on an object, it sends `from` with the recorded face point or plane name. A start the record
does not locate is refused, never built from the sketch plane. Golden cases `OffsetStart` and
`FromFaceBoss`.

### 3. Matrices: transposed, and in centimeters

**What goes wrong.** Fusion's `Matrix3D.asArray()` is row-major with the translation in the last
column, in centimeters. A SolidCraft occurrence transform carries the translation in the last
row, in millimeters. Doing only one of the two conversions turns a part, or puts it a tenth of
the way to where it belongs.

**Why it matters.** Every placed component inherits the error, and the same unit trap applies
to any position Fusion reports, such as a sketch plane's origin.

**How to spot it.** Check where the placed part lands, not only that it was placed.

**What the tool does.** `fusion_matrix_to_solidcraft()` does both conversions. Assemblies are not
built yet; each occurrence is reported with its converted placement, ready for an assembly step.

### 4. A centroid is a bearing, not a pick

**What goes wrong.** A sketch region is picked by a point inside it. The obvious point, the
region's centroid, is not always inside: in a ring it lies in the hole and picks the disc there,
and in a C shape it lies outside the region. Older extractors also transformed the centroid
twice on sketches off the XY plane, so every pick on a YZ sketch read `(-v, 0)`.

**Why it matters.** The wrong region is extruded and the script still builds. A ring becomes a
solid disc.

**How to spot it.** A profile point outside its own region, several profiles of one sketch that
share a point, or an "unknown profile" refusal.

**What the tool does.** The extractor records each region's loops as the sketch curves that
bound them (SCHEMA 18), and the translator picks the region by the curves of its outer loop,
which takes the holes with it. When a loop is not recorded, it falls back to the centroid in
sketch coordinates, read correctly from old and new records. Golden cases `RingProfile` and
`OffXYProfile`.

### 5. A draft hinges on its neutral plane

**What goes wrong.** The neutral plane is where a drafted wall keeps its size. The translator
used to send the XY plane for every draft. A wall hinged in the wrong place leans the right way
by the right angle and is still a different part: hinged at the top, a draft adds a wedge
below; hinged at the bottom, it removes one above.

**Why it matters.** The angle and the direction look right, so the error survives a visual
check.

**How to spot it.** Golden case `DraftHinge` has a closed-form volume for a draft hinged on the
top face. Hinged on XY, the same draft removes the wedge instead of adding it.

**What the tool does.** The extractor reads the neutral plane with the timeline rolled back, and
the translator sends it as an origin and a normal. A draft with no recorded neutral plane is
refused, never guessed.

### 6. Size order and tangent chains

**What goes wrong.** Fusion rounds all of a fillet feature's edge sets at once, while SolidCraft
takes one size per command, so the sets run one after another. A small round applied before a
large one beside it is refused where the two meet, or leaves a different part. Separately,
Fusion extends a picked edge along the edges tangent to it unless the set turns that off, and
SolidCraft's default is on. A set recorded with the chain off is rounded too far if the flag is
not sent.

**Why it matters.** Both errors are small in volume and change the shape where parts meet.

**How to spot it.** Compare each blend step's own volume change and face count with the
reference (lesson 15).

**What the tool does.** When every set records its size, the translator applies them largest
first and says so. The extractor records each set's tangent-chain flag (SCHEMA 18), and the
translator sends it explicitly. When the flag is missing, the translator takes the chain as on
and announces it. A chain that is off has no closed-form volume, so this is covered by unit
tests rather than a golden case.

### 7. Pick by geometry, never by index

**What goes wrong.** Face and edge numbers are a build's choice. The same number names a
different face under another kernel build, after a reopen, or on another solid. A draft applied
to faces picked by number tilted the wrong walls, and the kernel's correct refusal of the result
was misread as a kernel limit.

**Why it matters.** A pick by number works until it silently doesn't.

**How to spot it.** Before calling any "no face" refusal a kernel limit, print the picked face's
normal and centroid and confirm it is the one intended.

**What the tool does.** Every pick the translator writes is a point on the geometry, a point
inside a region, or the curves of a region's boundary. Numbers are never written. A tool that
matches points against a live model should take a point only when it is the unique nearest of
the recorded kind, and refuse otherwise.

---

## What the extractor has to record

The translator can only rebuild what the extractor wrote down. These lessons are the gaps that
made a rebuild wrong, and the fields that close them.

### 8. Never guess a selection

**What goes wrong.** A feature with a non-zero profile count but no recorded picks lost its
selection during extraction. Extruding every region of the sketch instead removed far more
material than the original, and every later step inherited it.

**Why it matters.** A step that fails honestly costs one investigation. A step that guesses
costs an investigation of every step after it.

**How to spot it.** `profile_count` differs from the number of profiles recorded. Check this
before blaming the kernel for any extrude.

**What the tool does.** The translator refuses such a step and calls it an extraction gap, and
refuses a partial selection the same way. It sends "all profiles" only when the feature itself
picked nothing.

### 9. Extrudes of a face

**What goes wrong.** An extrude can take a face of the model as its profile. Read on the
finished part, the feature's faces are the ones it created, not the one it was built on.

**Why it matters.** The pick misses, or finds a neighboring face, and the extrude grows from the
wrong place.

**How to spot it.** `profiles_unmapped` holds `BRepFace` entries and `profile_faces` is set.

**What the tool does.** The extractor reads face profiles with the timeline rolled back. The
translator sends them as `faces`. It refuses the step when some faces were not read, when a face
is not flat, or when one extrude mixes sketch regions with faces, since one SolidCraft extrude
takes one or the other. Golden case `FaceExtrude`.

### 10. Engraved and embossed text

**What goes wrong.** Part markings are sketch text cut into or raised from the part. Older
extractors did not record the text, so the extrude that cuts it had a profile count and no
profile.

**Why it matters.** The markings vanish from the rebuild, or the step is refused.

**How to spot it.** `profiles_unmapped` holds `SketchText` entries.

**What the tool does.** The extractor records each text's words, height, angle, position and
font, and on the extrude's pick, which sketch holds it. The translator draws the text in a new
sketch on the same plane and extrudes all of it, so no other feature's picks change. Two
conventions are not yet measured against Fusion, and every text step lists them as
assumptions: whether Fusion's position is SolidCraft's baseline start, and whether Fusion's
height is the capital height.

### 11. Driving and driven dimensions

**What goes wrong.** A driven (reference) dimension only reports a size that other constraints
already fix. Applied as a driving dimension, it over-constrains the sketch, and the whole sketch
is refused.

**Why it matters.** One reference dimension costs the whole sketch and every feature built
from it.

**How to spot it.** A sketch refused with "a dimension the sketch already determines".

**What the tool does.** The extractor records `is_driving`, and the translator leaves driven
dimensions out and counts them under that reason.

### 12. Dimensions between points

**What goes wrong.** Most size dimensions in a sketch attach to points, such as the two ends
of a line, and measure along X, along Y, or point to point. Without the points' identities and
the orientation, the translator dropped every one of them. It also dropped one-line
constraints such as horizontal and vertical. The rebuilt sketch then had the right shape at
the recorded size and ignored its parameters.

**Why it matters.** The part rebuilds once and stops being parametric: change a parameter and
nothing moves.

**How to spot it.** The coverage report's `relations.skipped` lists dimensions whose operand is
"not a translated curve or curve point". A rebuild that ignores a parameter change also shows
it.

**What the tool does.** The translator maps each recorded point to the curve point SolidCraft
names (`l1.start`, `c1.center`). The extractor records each linear dimension's orientation
(SCHEMA 18), sent as `horizontal`, `vertical` or a point-to-point `distance`. Horizontal and
vertical constraints are applied. A dimension with more operands than its kind takes is skipped
with that reason, never cut down to two. Golden case `DrivenWidth` rebuilds at a second
parameter value. Records below SCHEMA 11 do not identify sketch points at all, so re-extract them
before concluding that a part is not parametric.

### 13. Which solids a feature acts on

**What goes wrong.** In a design with several solids, a cut or join may act on only some of
them. Without that record, the rebuild applies it to every solid in its path.

**Why it matters.** Material disappears from a solid the original never touched, and the total
can still look close.

**How to spot it.** A step's solid count or per-solid volume differs from the reference.

**What the tool does.** The extractor records the solids each feature acts on
(`participant_bodies`) and the solids it leaves (`result_bodies`, SCHEMA 18). The translator
gives a new solid its Fusion name when the feature makes exactly one, and sends `targets` when
every participant is a solid it has named. Otherwise it lets the feature act on everything in
its path and announces that. Golden case `TargetedCut`.

### 14. Read consumed inputs rolled back

**What goes wrong.** A fillet destroys the edges it rounds, and a draft reshapes the faces it
tilts, so these inputs are gone from the finished model. A point read afterwards lies on the
moved face, which can be close enough to select a neighbor.

**Why it matters.** The pick looks valid and selects the wrong edge or face.

**What the tool does.** The extractor reads fillet edges, draft and shell faces, neutral
planes, face profiles, start faces and "to object" targets with the timeline marker rolled back
to just before the feature.

---

## Checking a rebuild

"It built" proves nothing. These lessons are about measuring the rebuild so that a wrong part
cannot pass.

### 15. Judge each step by what it adds

**What goes wrong.** Two errors of equal size and opposite sign cancel in the running total, and
both steps then look exact. A few cubic millimeters is invisible against a large part and can
be most of the feature that made it.

**Why it matters.** A total that matches hides both errors, and they surface later as a
mysterious failure.

**How to spot it.** For each step, compare the reference's change in volume with the rebuild's,
and judge the difference against that step's own change.

**What the tool does.** `stepcheck.py` compares the rebuild with the `state` the extractor
records after each step, step by step, and ranks steps by their share of the error.
`timeline_to_solidcraft.py --verify --per-step` builds the script cut at every step and prints
that table.

### 16. Volume is blind to shape and position

**What goes wrong.** A rebuild matched the volume for many steps while carrying far more faces
than the original, and that excess later made a mesher refuse the part. A feature built at the
wrong height keeps its volume.

**Why it matters.** Volume alone passes a part that is wrong in shape or in place.

**How to spot it.** Compare face count, solid count and bounding box at every step too.

**What the tool does.** The extractor counts faces at every step, and `stepcheck.py` flags a
face, solid-count or bounding-box difference even when the volume is exact. The worked
example's mistake shows a step that matches its volume and is caught by its box.

### 17. Fix the first divergence first

**What goes wrong.** A step built on a wrong part produces confident wrong diagnoses
downstream. A pick that found nothing was once traced to a join many steps earlier.

**Why it matters.** Everything after the first wrong step is measuring the consequences, not
the cause.

**What the tool does.** `stepcheck.py` names the first step with any flag. Fix that one and
measure again before reading anything after it. A Fusion step that adds nothing must also add
nothing in the rebuild, and that case is tested.

### 18. Never truncate an error

**What goes wrong.** A SolidCraft refusal lists every route it tried and why each declined, and
the clause that names the cause is usually last. Cutting the message to fit a column, a log
line or a transport removed that clause, and several diagnoses were built without it.

**Why it matters.** The cause was in the message all along.

**How to spot it.** Search the toolchain's error paths for slicing such as `[:200]` before
trusting a diagnosis drawn from a log.

**What the tool does.** Every error path keeps the whole message, and a unit test checks that
the last clause of a long refusal survives.

### 19. Workarounds announce themselves

**What goes wrong.** Silent workarounds hid the largest errors: a dropped taper, a pick held by
position, a convention assumed.

**Why it matters.** A workaround nobody sees is never revisited.

**What the tool does.** Anything the translator takes on trust goes into the step's
`assumptions` and into the report's summary, and is printed on every run.

### 20. Test the instrument on a known answer

**What goes wrong.** An instrument that cannot see what it measures reports a clean result. A
check that sampled only triangle corners reported "no overlap" for a cut that removed material.
A check limited to what changed since a baseline cannot see a defect that was already there. A
control that varies two things at once tells you nothing.

**Why it matters.** A clean result from a blind instrument is worse than no result.

**How to spot it.** Run the instrument on a case with a known answer, and on a control that must
come out clean, before trusting it on anything unknown.

**What the tool does.** The golden cases have closed-form answers, and each new one was shown to
fail on the previous translator before it was trusted. `stepcheck.py`'s tests include an
identical-run control.

### 21. An ignored parameter tests nothing

**What goes wrong.** A command can accept a parameter it does not recognize and run as if it
were absent. A comparison that depended on that parameter then tests something else.

**Why it matters.** The test passes for the wrong reason, and keeps passing after the feature
breaks.

**What the tool does.** Each golden case that depends on a parameter (`convention`,
`start_offset`, `from`, `faces`, `targets`, a neutral plane, a loop pick) has a closed-form answer
that changes when the parameter is dropped. Running the CLI with `--param-check strict` also
refuses unknown parameters.

### 22. Your own export is not a reference

**What goes wrong.** A STEP file exported from the rebuild and imported again disagreed with
the rebuild it came from by a large margin. A saved `.solidcraft` file replays its timeline when
reopened, and can differ from what was built in the running program.

**Why it matters.** A diagnosis built on a bad copy chases a difference that is not there.

**How to spot it.** Before comparing anything against a saved copy, measure the original and
the copy and check that they agree. Compare live with live, or Fusion's export with Fusion's
export.

### 23. Test whether a refusal is right

**What goes wrong.** A kernel refusal can be correct (the result would have been malformed) or
false (the geometry is sound and a check is too strict). They need opposite fixes. A message
such as "not supported yet" is not proof of a kernel gap: one such refusal disappeared once an
earlier feature was placed correctly.

**Why it matters.** Filing a correct refusal as a bug wastes everyone's time, and accepting a
false one leaves the part unbuilt.

**How to spot it.** Let the refused result through behind a switch and measure it against a
closed form. Run all four boolean operations on the failing pair, not just the one that failed.
Narrow it down by intersecting the inputs with a small box around the failing spot. Write a
minimal reproduction from primitives before filing anything.

### 24. SolidCraft's kernel is solidcore

Since version 0.40, SolidCraft's booleans, blends and sweeps run on the solidcore kernel.
Findings from earlier versions need re-testing before they are quoted. Report a kernel defect as
a solidcore regression case: primitives only, expected values derived by hand, and no face or
edge counts that are the kernel's own choice. Two traps in that suite: an exported failing case
keeps its recorded error as the expectation, so it grades as a pass when it fails again. And
the suite's runner does not run SolidCraft's full validity check, so a green run can still be a
SolidCraft refusal. Confirm a fix with the SolidCraft CLI built on the same kernel revision.

### 25. Compare against upstream

Judge a branch against a named upstream commit, never against another long-running branch. A
working branch carried several failures of its own making, and they were mistaken for noise
from the platform.

---

## Running long jobs

Extraction and verification runs take minutes to hours. These lessons are about telling a run
that finished from one that died, and not wasting the slow resource, which is time in Fusion.

### 26. A timeout is a cut-off

**What goes wrong.** Builds were given deadlines from a guess, stopped at the deadline, and
reported as a kernel hang. A control of the same design then took far longer than the deadline
and finished.

**Why it matters.** A guess became a bug report.

**How to spot it.** Time one full build of a comparable design first, set the deadline from that
measurement with margin (three times is a sound start), and report a stopped build as "cut off
at N seconds".

**What the tool does.** `--timeout` sets the deadline. A build that reaches it is reported as cut
off, counted separately, and never treated as a pass or a failure.

### 27. Watch the exit, not a success line

**What goes wrong.** A watcher waited for a line the job prints when it finishes. A job killed
for memory prints nothing, so nothing noticed for over an hour.

**Why it matters.** An hour of waiting on a job that was already dead.

**How to spot it.** Wrap the job so the parent always writes the exit status, for example
`bash -c 'job ...; echo "JOB-EXIT $?"' > log`, and watch for that line. Silent, empty output
under a memory limit usually means the out-of-memory killer; check the system log.

### 28. A quiet log is not a hang

**What goes wrong.** Python buffers output that goes to a file, so the log can lag the run by
minutes. A run was killed as hung while it was still finishing a call every second or two.

**Why it matters.** Killing a healthy run throws away its work.

**How to spot it.** Run with `PYTHONUNBUFFERED=1`, and judge whether a run is alive from
per-call output or a per-call deadline, never from when a log file last changed.

### 29. A queue with verdicts on disk

When several parts are worked one after another, keep the place in a file with one row per part
and one of four statuses:

- `TODO`: ready to work on.
- `DONE`: the exit condition holds.
- `BLOCKED`: final; a kernel defect shown to be one, or a gap only a new Fusion run can close.
- `HOLD`: not ready, for a reason outside the loop, such as a translator gap or missing data.

Write the row back before the job ends, because the status is the progress. Group holds by
cause, and check that grouping against what the extractor actually writes before trusting a
count of what a fix would unlock. [`RUNBOOK.md`](RUNBOOK.md) describes the loop.

### 30. Batch changes before a Fusion run

Extracting a large hub takes tens of minutes, and Fusion has no command line, so a person has to
start each run. Batch every extractor change before asking for one. The `SCHEMA` number makes a
re-run upgrade older files in place. Try a risky change on one design first. Never put a modal
dialog between planning a run and doing it: an informational message box stalled a real run for
hours with nobody there to dismiss it.
