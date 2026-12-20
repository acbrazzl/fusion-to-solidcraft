# Troubleshooting

Start here when a rebuild disagrees with Fusion or refuses a step. Find the symptom you see,
check the likely cause against the record or the coverage report, and apply the fix. The
lesson numbers point to [`LESSONS.md`](LESSONS.md) for the full story.

Before anything else, run `timeline_to_solidcraft.py <design>.timeline.json --verify --per-step`
and read the first divergence it names. Fix that step first: later steps are usually wrong only
because they sit on it.

## The rebuild is wrong

| Symptom | Likely cause | Fix | Lesson |
|---|---|---|---|
| A symmetric extrude is half as thick as the original | the record's distance is per side and was read as the total | re-extract (SCHEMA 17 or later records `symmetric_full_length`); the translator then sends the right convention | 1 |
| Volume matches at a step, bounding box does not | the feature starts in the wrong place: an offset or an object start was dropped | re-extract so `start_offset`, `start_plane` or `start_point` is recorded | 2, 16 |
| A boss or pad adds no volume | its start lies inside the part, so the join adds nothing | as above | 2 |
| A ring or tube comes out solid, or as the inner disc | the region was picked by its centroid, which lies in the hole | re-extract to SCHEMA 18 so profile loops are recorded | 4 |
| "unknown profile at [-v, 0]" on a sketch off the XY plane | a SCHEMA 16 or older record whose profile point was transformed twice | update the translator (it reads the sketch-space centroid); re-extract for loop picks | 4 |
| A draft leans the right way and the volume is still wrong | the draft is hinged on the wrong plane | check `neutral_point` and `neutral_normal` in the record | 5 |
| A round reaches along edges it should not | the edge set's tangent chain was off in Fusion, and SolidCraft's default is on | re-extract to SCHEMA 18 so `tangent_chain` is recorded | 6 |
| A cut removes material from a solid it should not touch | the cut's participants were not applied | re-extract to SCHEMA 18 so new solids are named (`result_bodies`) | 13 |
| Changing a parameter changes nothing in the rebuilt part | the sketch's dimensions were skipped | translate with `--constraints`; read `relations.skipped` in the coverage report; re-extract records below SCHEMA 11 | 12 |
| Same volume, more faces than the original | the shape differs, often split faces or an extra seam | compare face counts per step and find where they first differ | 16 |
| Every step after one is flagged | one early step is wrong and the rest inherit it | fix the first divergence only, then measure again | 17 |

## A step is refused or untranslated

| Message in the coverage report | Likely cause | Fix | Lesson |
|---|---|---|---|
| `profile_count N but no profile recorded: an extraction gap` | the extractor could not read the selection | re-extract; if it persists, check `profiles_unmapped` for the type that could not be read | 8 |
| `extrudes sketch regions and model faces together` | one Fusion extrude used both | not translatable as one SolidCraft extrude; rebuild it by hand as two | 9 |
| `extrudes a face that is not flat` | a curved face was used as the profile | not translatable today | 9 |
| `extrudes sketch text ... whose text was not captured` | a record older than SCHEMA 17 | re-extract | 10 |
| `starts from an object the record does not locate` | a From Object start without `start_plane` or `start_point` | re-extract to SCHEMA 18 | 2 |
| `no neutral plane recorded` | a draft whose neutral plane was not read | re-extract; the extractor reads it rolled back | 5 |
| a sketch refused with "a dimension the sketch already determines" | a driven (reference) dimension applied as driving | re-extract (SCHEMA 17 records `is_driving`) | 11 |
| `occurrence` with a `placement_mm` | assemblies are not built yet | use the reported placement in your own assembly step | 3 |

## The build or the run misbehaves

| Symptom | Likely cause | Fix | Lesson |
|---|---|---|---|
| A build reported as "cut off" | it reached `--timeout` | time one full build of a similar design and set `--timeout` to about three times that | 26 |
| A kernel refusal that looks like a SolidCraft bug | it may be a correct refusal of a malformed result | test it against a closed form before filing; file kernel defects as solidcore regression cases | 23, 24 |
| A long job looks hung, its log has not moved | Python buffers output sent to a file | run with `PYTHONUNBUFFERED=1` and watch per-call output | 28 |
| A job stopped and printed nothing | killed from outside, often for memory | wrap it so the exit status is always written, and check the system log | 27 |
| `solidcraft-cli not found` | the CLI is not on `PATH` | set `SOLIDCRAFT_CLI` to the full path of the binary | |
| A golden case fails its strict parameter check | the CLI does not know a parameter the translator sends | the CLI version is too old or renamed it; see [`SUPPORT.md`](SUPPORT.md) | 21 |
| Fusion's window is unresponsive during extraction | Fusion is listing and opening designs | leave it; set `LIMIT` to a small number for a first run | 30 |

## Still stuck

[`RUNBOOK.md`](RUNBOOK.md) has the full method, including how to write a four-part brief for a
step you cannot explain. When you open an issue, include the coverage report's entry for the
step and the per-step table. Leave out the timeline itself, because it contains your design.
