# Contributing

Contributions are welcome: a feature type the translator does not handle, a convention it gets
wrong, a test on a version nobody has tried. This page covers how to test a change, the few
rules the code follows, and credit for ideas that came from forks.

## Test a change

Run both suites before opening a pull request:

```bash
python -m unittest discover -s tests -v     # no Fusion, no CLI
python golden/run_golden.py                 # needs solidcraft-cli
```

CI runs the unit tests, byte-compiles everything, and loads every script's `--help`. It cannot
run the golden suite, because that needs the CLI, so say in your pull request which CLI version
you ran it on.

## Add a golden case

A golden case is an invented shape whose volume you can work out by hand. It is the strongest
test this repository has.

1. Write the record the extractor would write for the shape, as a `case_...` function in
   `golden/run_golden.py`.
2. Derive the expected volume in closed form, in the function's docstring or comments. If
   placement matters, return a bounding-box check too, and a parameter change if the case is
   about parameters.
3. Show that the case fails on the translator before your change, and say how in the pull
   request. A case that passes on both sides tests nothing.
4. Use invented, irregular dimensions (27.613, not 25), so the case cannot be mistaken for, or
   traced to, a real part.

## Rules the code follows

These come from [`docs/LESSONS.md`](docs/LESSONS.md), and each one exists because breaking it
once built a wrong part.

- **Refuse, never guess.** When the record does not say what a feature needs, report the step
  as untranslated with a reason. Do not fill the gap with a plausible default.
- **Announce what you assume.** Anything taken on trust goes through `assume()`, so it appears on
  the step and in the report on every run.
- **Keep errors whole.** Never slice an error message to fit a column or a log line.
- **Pick by geometry.** Points on edges and faces, points inside regions, or the curves of a
  region's boundary; never an index.
- **Bump `SCHEMA`** in the extractor whenever the record's shape changes, and note what it adds
  in the comment beside it and in [`CHANGELOG.md`](CHANGELOG.md).
- **Keep design data out.** No real design's records, geometry, dimensions, names or pictures in
  code, tests, issues or pull requests. `.gitignore` keeps pipeline output out; the worked
  example under `examples/` is the only record in the repository, and it is invented.
- Write US English, and keep user-facing text plain.

## Credit for ideas from forks

Several improvements here were prompted by work in public forks of this repository. They are
reimplemented with their own tests, not copied, and the credit belongs to the forks' authors.

- **graphics80**: the refusals of an extrude that mixes sketch regions with faces, of a partial
  set of faces, and of a curved face profile. The same fork also translates ellipses, through-all
  extents and full-length threads. Those are not in this release, and porting them is welcome.
- **clawntl**: looking up the CLI under `Program Files\SolidCraft` on Windows. The same fork also
  has exact NURBS splines, removal of the duplicate curves Fusion keeps in sketches, per-solid
  measurements after every step, and a per-component rebuilder that matches solids by their
  measurements and renames them. Each would be a good next step here.

If your fork has an idea that belongs upstream, a pull request with a failing test is the
quickest way to land it.
