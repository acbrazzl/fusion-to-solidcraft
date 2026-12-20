# Changelog

Notable changes, newest first. The record format is versioned by `SCHEMA` in
`fusion/ExtractTimeline/ExtractTimeline.py`; a change that bumps it says so here.

## Unreleased

This release makes a rebuild prove itself step by step. It also fixes conventions that built
the wrong part without an error, and records what the translator needs to rebuild more of a
design.

### Added

- **Per-step checking.** `stepcheck.py` compares the rebuild with Fusion's measurements after
  every step: what each step adds to the volume, face and solid counts, and the bounding box.
  It names the first divergence. `timeline_to_solidcraft.py --per-step` runs it.
- `--timeout` on the translator. A build that reaches it is reported as cut off, separately from
  failures.
- **SCHEMA 17** in the extractor: driving/driven flag on dimensions, sketch text, the solids a
  feature acts on, the symmetric "full length" flag, faces counted per step, and profile
  points in sketch coordinates.
- **SCHEMA 18** in the extractor: profile loops as curves, the tangent-chain flag per edge
  set, the orientation of linear dimensions, the solids each feature leaves, start planes, and
  start faces read with the timeline rolled back.
- Translation of From Object starts (`from`), engraved and embossed text (`sketch.text`), extrudes
  of a model face (`faces`), dimensions between sketch points (horizontal, vertical or point to
  point), horizontal and vertical constraints, and the solids a cut or join acts on (`targets`,
  with new solids named as in Fusion).
- A worked example under `examples/bracket/`, with pictures, and the pages `docs/EXAMPLE.md`,
  `docs/LESSONS.md`, `docs/TROUBLESHOOTING.md`, `docs/SUPPORT.md` and `docs/RUNBOOK.md`.
- Unit tests under `tests/`, which need neither Fusion nor the CLI, run in CI.
- Golden cases `SymmetricSlab`, `OffsetStart`, `FaceExtrude`, `DraftHinge`, `OffXYProfile`,
  `RingProfile`, `FromFaceBoss`, `TargetedCut` and `DrivenWidth`. Each fails on the previous
  translator. The golden runner can now check a bounding box and a parameter change, and it builds
  every case with strict parameter checking.
- On Windows, the CLI is also looked up under `Program Files\SolidCraft`.

### Fixed

- A symmetric extrude is built per side, as Fusion means it, not at half the thickness.
- An offset start is kept, so the part is no longer built in the wrong place.
- Profile picks on sketches off the XY plane use the right coordinates.
- A ring is picked by its boundary, not by its centroid, which lies in the hole.
- A draft hinges on its recorded neutral plane, not on XY.
- Fillet and chamfer sets are applied largest first, and with the tangent-chain flag as recorded.
- Driven dimensions are not applied as driving ones.
- A dimension with more operands than its kind takes is skipped with a reason, not cut to two.
- Fusion's occurrence matrix is transposed and converted from centimeters.
- Error text is kept whole in every script.
- CI runs on pushes to `main` (it named `master`).

### Changed

- A selection that was not recorded is refused as an extraction gap instead of extruding every
  region of the sketch. Partial selections, mixed regions and faces, and curved face profiles
  are refused too.
- Anything the translator takes on trust is listed as an assumption on its step and in the
  report.
- Default folders moved under one root, `~/fusion-to-solidcraft/` (override with
  `FUSION_TO_SOLIDCRAFT_HOME`).
- The CLI is found through `SOLIDCRAFT_CLI`, then `PATH`. The guesses at a SolidCraft checkout
  next to this one and at a personal tools folder are gone.

### Not yet tested

- The SCHEMA 17 and 18 extractor changes have been tested against stand-in Fusion objects, not
  yet in Fusion.
- Only `solidcraft-cli` 0.54.0 has been tested. See `docs/SUPPORT.md`.

## Initial release

Fusion scripts to export every design and extract its timeline. Outside Fusion: STEP
migration with volume and area checks, timeline translation to SolidCraft scripts, a library
builder, an `.f3d` preview inventory, and the first golden suite.
