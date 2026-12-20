# Runbook: rebuilding one Fusion timeline and proving it matches

This runbook gets a design from Fusion into SolidCraft as an editable timeline, and proves step
by step that the rebuild is the same solid as the original. "Every step builds" is not the finish
line: the worst errors in past rebuilds built cleanly and reported success. The finish line is
the exit condition at the end of this file.

The runbook covers the inputs to collect, the loop to run on each design, what to write down when
a step diverges, and how to work through a family of designs unattended. The reasons behind each
rule are in [`LESSONS.md`](LESSONS.md), cited by number.

## Inputs

1. **The record.** Run `ExtractTimeline` in Fusion with `MEASURE_EACH_STEP` and
   `ROLLBACK_FOR_EDGES` on. Check the file's `schema`. Below 18 it lacks profile loops, tangent
   chains, dimension orientation and solid names (lessons 4, 6, 12, 13). Below 17 it also lacks
   driving flags, sketch text, participants and per-step face counts (lessons 10, 11, 13, 16),
   and below 11 it cannot express linear dimensions at all (lesson 12). Re-extract rather than
   work around an old schema; [`SUPPORT.md`](SUPPORT.md) lists what each version adds.
2. **Fusion's own measurements.** `ExportAllDesigns` writes the STEP and the volume Fusion
   measured. The per-step `state` in the record is the step-by-step reference.
3. **A SolidCraft CLI build**, and the commit it was built from. Note it in every report
   (lesson 25).

Before anything else, check the record for extraction gaps: any step whose `profile_count`
differs from what was recorded, `*_missing` flags, and `profiles_unmapped`. Those are fixed by
re-extracting, not in the translator (lesson 8).

## The loop

One pass of the loop works on one subject: the earliest divergence.

1. **Translate and build per step.**

       python timeline_to_solidcraft.py part.timeline.json --verify --per-step \
           --constraints --timeout <seconds>

   [`EXAMPLE.md`](EXAMPLE.md) shows this command on an invented part, with its output.

   Set `--timeout` from a measured build of the same design with margin, never from a guess
   (lesson 26).
2. **Read the coverage report before the numbers.** Every untranslated step has a reason, every
   skipped constraint and dimension has a reason, and every assumption is listed. An assumption is
   a place the rebuild may be wrong while looking right (lesson 19).
3. **Read the per-step table.** Each row compares what the step adds, not the running total, and
   flags face, solid-count and bounding-box differences as well as volume (lessons 15, 16). Rank by share
   of error: a step that is half wrong can hide behind a later step that is wrong the other way.
4. **Work the first divergence only** (lesson 17). Everything after it is measuring that fault as
   well as its own.
5. **Change one thing, rebuild, measure again.** A fix is a fix for this design only when this
   design's per-step table says so.

## When a step diverges: the four-part brief

Write these four parts down for the step, with pictures. Prose about geometry is not a substitute
for a picture of it.

1. **The step**: what the record asks for and what was actually sent. The gap between the two is
   often the defect.
2. **The selection, with a picture**: which regions or faces the picks resolve to, their areas and
   a point inside each. If the count differs from the record's, the selection is the defect.
3. **The tool, with a picture**: build the material being added or removed as its own solid and
   render it inside the target, translucent target and solid tool. This is the most useful single
   artifact; one render once showed a cutting tool floating above the material it was meant to
   cut.
4. **The error, verbatim and whole**, including the first attempt before any fallback
   (lesson 18).

Then decide which of three kinds the defect is:

- **Extraction**: an attribute was never captured. Fix the extractor and re-run it.
- **Translation**: a convention differs or a parameter is dropped. Fix the translator, add a golden
  case with a closed-form answer, and show the case fails before the fix.
- **Kernel**: test whether the refusal is right before calling it a defect (lesson 23), then
  contribute a regression case (lesson 24).

## Verifying a change

- **Translator change**: add a case to `golden/run_golden.py` whose expected volume (and, if
  position matters, bounding box) is derived by hand from invented dimensions. Run it on the
  previous translator and record that it fails, then on the new one. Run
  `python -m unittest discover -s tests` and the whole golden suite.
- **Extractor change**: add a test to `tests/test_extractor.py` that feeds the reader stand-in API
  objects, and show it fails on the previous extractor. That proves what the reader records from
  a given API answer, not what Fusion answers. The second half is a real extraction of one design
  known to exercise the change, with the recorded field checked by hand, before a whole-hub run.
  Bump `SCHEMA` so resumable runs upgrade older files.
- **Instrument change** (a checker, a classifier, a comparison): run it on a known answer and on a
  control that must come out clean, before reading it on anything unknown (lesson 20).

## Exit condition

A design is done when, for every step:

- the volume matches the reference within tessellation noise (1e-3 relative of the step's own
  change, with an absolute floor);
- face count, solid count and bounding box match, or the difference is understood and written
  down;
- no step is built with a dropped attribute or an unlisted assumption;
- the model still follows its parameters: change each user parameter and check that each
  dimension that names it moves to the value its expression gives, while constant dimensions stay
  put.

A step may also end blocked on kernel behavior that has been shown to be correct. That is a
legitimate end state if the report says which step, which operation, what was ruled out, and what
the remaining unexplained variable is.

## A family of designs, unattended

To work several designs in sequence, keep a queue file with one row per design and one of four
statuses: `TODO`, `DONE`, `BLOCKED` or `HOLD` (lesson 29).

- One job takes the first `TODO` row, works that design to the exit condition or a real blocker,
  writes the row back as `DONE` or `BLOCKED` with a one-line reason, and stops.
- `HOLD` is not the loop's work. It marks a design waiting on a translator gap or on data only a
  Fusion run can supply. Find out what the hold is before grinding at it.
- Run the loop serially when it needs Fusion: there is one Fusion window, and two loops fight over
  it.
- Watch each job's own exit line, not a success marker it prints (lesson 27), and judge liveness
  from per-call output with unbuffered logs (lesson 28).
- Re-generating the queue must keep every `DONE` and `BLOCKED` verdict and recompute only the rest.

## Keep design data out of anything shared

An extracted timeline is the full design. Its dimensions identify it as surely as its name. Bug
reports, regression cases, issues and pull requests use invented plain geometry (blocks,
cylinders, simple brackets) with invented dimensions that match no real part. A reproduction built
from a real part's numbers has to be re-dimensioned at the source, not re-spelled. Check every
outgoing text, file and commit message against the design's own record before it leaves the
machine.

[`TROUBLESHOOTING.md`](TROUBLESHOOTING.md) maps common symptoms to their causes.
