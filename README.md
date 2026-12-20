# fusion-to-solidcraft

Move your Autodesk Fusion designs to [SolidCraft](https://github.com/tangency-labs/solidcraft), an
open-source parametric CAD application, and keep them editable. These scripts read each design's
timeline in Fusion (its parameters, sketches and features). They rebuild it feature by feature
in SolidCraft and then prove the rebuild matches. The proof is step by step: after every feature,
the rebuilt part's volume, face count and bounding box are compared with what Fusion measured at
the same point. When something differs, the tool names the first step that went wrong instead
of reporting a final total that only looks close.

![The example bracket rebuilt in SolidCraft, after its last step](docs/images/bracket-step4.png)

The rest of this page covers a five-minute tour on an example part that needs no Fusion, then
moving your own designs, then how the checking works and what translates today.

## Five-minute quickstart (no Fusion needed)

The repository ships an invented example, an L-bracket recorded the way the Fusion script
records a real design. Translating it and checking every step shows the whole loop without a
Fusion license.

1. Install Python 3.9 or later and `solidcraft-cli`. Put the CLI on your `PATH`, or point the
   `SOLIDCRAFT_CLI` environment variable at it.
2. Clone this repository and run, from its root:

   ```bash
   python timeline_to_solidcraft.py examples/bracket/bracket.timeline.json \
       -o /tmp/bracket.json --verify --per-step
   ```

3. Read the table it prints. Each row is one step of the timeline: what Fusion's step added to
   the volume, what the rebuild's step added, the face counts, and any flags.

   ```text
   step  name                       ref delta     our delta      error    share   faces r/o  flags
      0  Profile                        0.000         0.000     +0.000        -         0/0
      1  Bracket                     4252.690      4252.690     +0.000     0.0%         8/8
      2  Window                         0.000         0.000     +0.000        -         8/8
      3  Cutout                      -323.330      -323.330     +0.000     0.0%       12/12
      4  Corner                        22.398        22.398     -0.000     0.0%       13/13

   no divergence found at this tolerance
   ```

4. Now run the same command on `examples/bracket/bracket-mistake.timeline.json`. That record has
   one wrong flag. The table then flags step 1 with half the volume and names it as the first
   divergence.

[`docs/EXAMPLE.md`](docs/EXAMPLE.md) walks through the example step by step, with pictures. To
check the tool itself, run `python -m unittest discover -s tests` (no CLI needed) and
`python golden/run_golden.py` (needs the CLI).

## Moving your own designs

Your own designs need Fusion, signed in to the account that owns them. Two scripts run inside
Fusion and write files. Everything after that runs outside Fusion, on any machine with Python
and `solidcraft-cli`.

### Install the Fusion scripts

Copy the two folders under `fusion/` into Fusion's scripts folder:

- Windows: `%APPDATA%\Autodesk\Autodesk Fusion 360\API\Scripts\`
- macOS: `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/`

You then have `Scripts/ExportAllDesigns/ExportAllDesigns.py` and
`Scripts/ExtractTimeline/ExtractTimeline.py`. In Fusion, open
**Utilities → Add-Ins → Scripts and Add-Ins**, where both appear under *My Scripts*.

Settings are constants at the top of each script. Every output folder sits under
`~/fusion-to-solidcraft/` by default.

| Script | Setting | Meaning |
|---|---|---|
| `ExportAllDesigns` | `OUT_DIR` | Output folder (default `~/fusion-to-solidcraft/export`) |
| | `EXPORT_STEP`, `EXPORT_F3D` | Which files to write per design |
| | `ALL_HUBS` | Walk every hub you belong to, not only the active one |
| `ExtractTimeline` | `OUT_DIR` | Output folder (default `~/fusion-to-solidcraft/timeline`) |
| | `SELECT` | `"all"`, a group name from `GROUPS`, `"list"` (paths in `SELECT_LIST`), or a substring of the design name or folder |
| | `LIMIT` | Stop after this many designs; `0` means no limit. Use a small number for a first run |
| | `ROLLBACK_FOR_EDGES`, `MEASURE_EACH_STEP`, `PROBE_UNMAPPED` | Roll back to read inputs a feature consumes; record measurements after every step; record what unrecognized feature types expose |

### Run

1. **ExportAllDesigns** (in Fusion) writes one STEP and one F3D per design under
   `OUT_DIR/<Hub>/<Project>/<folders>/`. It also writes `manifest.json` with Fusion's own volume,
   area and solid count per design. Only visible solids are measured, because only visible
   solids are exported. Designs already exported are skipped, so the run can be restarted.
2. **ExtractTimeline** (in Fusion) writes one `<Design>.timeline.json` per design. The file
   holds the user parameters with their expressions, sketch curves, constraints and dimensions,
   each feature with its inputs, and Fusion's measurements after every step. Designs already at
   the current `SCHEMA` are skipped.

Both scripts are meant to be started and left alone. A large hub takes a long time, and Fusion's
window can stay unresponsive for minutes while designs are listed.

Then, outside Fusion:

| Script | Reads | Produces |
|---|---|---|
| `timeline_to_solidcraft.py` | a `.timeline.json`, or a folder with `--all` | a SolidCraft command script per design, and a `.coverage.json` that lists every step translated or not (with the reason) and every assumption made. `--verify` builds the script and compares it with Fusion's numbers; `--per-step` checks every step (see `stepcheck.py`); `--timeout` sets how long one build may take before it is reported as cut off |
| `stepcheck.py` | a `.timeline.json` and the rebuild's per-step states | the per-step table: what each step adds against what Fusion's step added, face and solid counts, bounding box, and the first divergence |
| `migrate.py` | the export folder and `manifest.json` | imports each STEP with `solidcraft-cli`, compares volume and area with Fusion's, and writes `migration-report.json`. `--convert` also saves a `.solidcraft` file per design, `--thumbs` a PNG |
| `build_library.py` | the timelines and the export | one `.solidcraft` file per design, by the best route available: the rebuilt timeline (editable) or the STEP import (exact, not editable). `library.json` says which route each design took |
| `f3d_inventory.py` | a folder of `.f3d` files | an HTML contact sheet of every design's preview, cross-referenced with the migration report. Needs `pip install zstandard` |

Each script prints `--help`. When a rebuild disagrees with Fusion,
[`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) lists the usual symptoms, their causes and
the fix. [`docs/RUNBOOK.md`](docs/RUNBOOK.md) is the step-by-step method for taking one design
to a proven match.

## How a rebuild is checked

A rebuild counts as correct only when it matches Fusion's measurements. Building without an
error proves nothing, so the tool compares the part at several levels.

- **Whole design.** The rebuilt volume is compared with the volume Fusion reported. The
  tolerance (1e-3 relative) comes from a control part: SolidCraft measures curved faces from a
  tessellation, so a plain cylinder reads about 1e-4 under its exact volume.
- **Every step.** `ExtractTimeline` rolls Fusion's timeline marker to each step and records the
  volume, face count, solid count and bounding box there. `--per-step` builds the translated
  script cut at each step, and `stepcheck.py` compares the two. Each step is judged by what it
  adds, because two opposite errors cancel in a running total. Faces and the bounding box are
  compared as well as volume, since a feature built at the wrong height keeps its volume and
  moves the box.
- **Nothing dropped silently.** An untranslated step is listed with its reason. A selection that
  could not be read is refused, never guessed. Anything taken on trust is listed under
  `assumptions`, and error text is kept whole.
- **A cut-off is not a result.** A build that has not answered by `--timeout` is reported as
  cut off, separately from builds that failed.

[`docs/LESSONS.md`](docs/LESSONS.md) explains why each of these checks exists. Every one of them
caught a rebuild that built cleanly and was wrong.

## What translates

| | |
|---|---|
| **Translated** | sketches (lines, arcs, circles, splines by fit points, text) with constraints and driving dimensions; extrude (one side, two sides, symmetric, offset start, from a face or plane, to an object, taper, from a sketch region, a model face or sketch text, limited to the solids it acts on); revolve; fillet and chamfer (per edge set, tangent chains as recorded); shell; draft (on its recorded neutral plane); offset faces |
| **Not yet translated** | loft, sweep, hole, pattern, mirror, combine, thread, sheet metal, ellipses, through-all extents, and assemblies (placements are converted and reported, not built) |

Designs with no modeling history, such as imported solids, have no timeline to translate. For
those, the STEP route in `migrate.py` and `build_library.py` is the right result.
[`docs/SUPPORT.md`](docs/SUPPORT.md) lists which Fusion record versions and which `solidcraft-cli`
versions have been tested, and what each record version adds.

## Documentation

| Page | For |
|---|---|
| [`docs/EXAMPLE.md`](docs/EXAMPLE.md) | the worked example, step by step with pictures |
| [`docs/LESSONS.md`](docs/LESSONS.md) | the ways a rebuild goes wrong while looking right, and what the tool does about each |
| [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) | symptom, cause and fix, in one table |
| [`docs/SUPPORT.md`](docs/SUPPORT.md) | tested and untested versions |
| [`docs/RUNBOOK.md`](docs/RUNBOOK.md) | the method for taking one design to a proven match |
| [`CHANGELOG.md`](CHANGELOG.md) | what changed, by release |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | tests, conventions, and credit for ideas from forks |

## Design data stays out of this repository

`.gitignore` excludes geometry (`*.f3d`, `*.step`, `*.stl` and the rest), every JSON, HTML and
CSV output of the pipeline, and renders. The only exceptions are the invented example under
`examples/` and its pictures under `docs/images/`. Keep it that way in forks, because an
extracted timeline contains the full design.

The scripts use only Fusion's public Python scripting API. They do not read, parse or
reverse-engineer the `.f3d` format; `f3d_inventory.py` reads only the preview images an `.f3d`
archive carries as ordinary zip entries.

## License

Apache License 2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).

Not affiliated with or endorsed by Autodesk, Inc. Autodesk and Fusion are trademarks of
Autodesk, Inc.
