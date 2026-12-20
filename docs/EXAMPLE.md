# Worked example: an L-bracket, step by step

This page takes one small part through the whole loop: the record Fusion would write, the
SolidCraft script it becomes, the per-step check, and what a wrong record looks like when the
check catches it. The part is invented and plain on purpose, so every number can be checked by
hand. Nothing here needs Fusion.

The files are in [`examples/bracket/`](../examples/bracket/):

| File | What it is |
|---|---|
| `bracket.timeline.json` | the record, in the format `ExtractTimeline` writes |
| `bracket-mistake.timeline.json` | the same record with one wrong flag |
| `make_timeline.py` | writes both records from the dimensions at its top |
| `render_steps.py` | renders the pictures on this page |

## The part

The bracket is an L-shaped profile extruded to a width, with a rectangular window cut through
its base and a round in the inside corner. It has five timeline steps.

| Step | Name | Feature | What it does |
|---|---|---|---|
| 0 | Profile | sketch on XY | the L: six lines |
| 1 | Bracket | extrude, symmetric | the L extruded 9.283 mm to each side of the sketch |
| 2 | Window | sketch on XY | a rectangle that crosses the base |
| 3 | Cutout | extrude, cut, symmetric | removes the window, 4.451 mm to each side |
| 4 | Corner | fillet | rounds the inside corner, radius 2.371 mm |

<table>
<tr>
<td><img src="images/bracket-step1.png" alt="After step 1: the extruded L" width="300"></td>
<td><img src="images/bracket-step3.png" alt="After step 3: the window cut through the base" width="300"></td>
<td><img src="images/bracket-step4.png" alt="After step 4: the inside corner rounded" width="300"></td>
</tr>
<tr><td>after step 1</td><td>after step 3</td><td>after step 4</td></tr>
</table>

## What the record holds

A timeline record is a list of steps. Each step carries what the feature needs and what Fusion
measured after it. The extrude in step 1 shows the fields that matter most:

```json
{
  "index": 1, "name": "Bracket", "entity": "ExtrudeFeature",
  "operation": "3", "extent_type": "2",
  "extent_definition": "SymmetricExtentDefinition", "symmetric_full_length": false,
  "distance": {"expression": "9.283 mm", "value_mm": 9.283},
  "profile_count": 1, "result_bodies": ["Bracket"],
  "profiles": [{"sketch": "Profile", "point": [...], "centroid_sketch": [...],
                "loops": [{"outer": true, "curves": ["edge0", "edge1", ...]}]}],
  "state": {"solid_bodies": 1, "volume_mm3": 4252.690..., "faces": 8,
            "bbox_mm": [[0, 0, -9.283], [38.417, 21.539, 9.283]]}
}
```

Each field earns its place:

- `symmetric_full_length: false` says the distance is per side, so the bracket is twice 9.283 mm
  wide. SolidCraft reads a symmetric distance as the total unless told otherwise, so without this
  flag the rebuild comes out half as wide.
- `profiles[].loops` names the region by the curves of its outer loop. The centroid is kept as a
  fallback, but a centroid can fall outside its own region (in a ring it lies in the hole).
- `result_bodies` gives the solid's name, so the cut in step 3 can say it acts on `Bracket` and
  on nothing else.
- `state` is Fusion's measurement after the step. In this example it comes from closed forms in
  `make_timeline.py`, because there is no Fusion run behind it.

Step 4 records `tangent_chain: false` on its edge set. Fusion extends a picked edge along the
edges tangent to it unless that is off, and SolidCraft does the same by default, so the flag
has to be sent explicitly.

## Translate and check

From the repository root:

```bash
python timeline_to_solidcraft.py examples/bracket/bracket.timeline.json \
    -o /tmp/bracket.json --verify --per-step
```

The translator writes `/tmp/bracket.json` (15 SolidCraft commands) and
`/tmp/bracket.coverage.json`. It then builds the script once whole and once cut after each
step:

```text
Bracket: 5/5 steps translated (100%), 15 commands
step  name                       ref delta     our delta      error    share   faces r/o  flags
   0  Profile                        0.000         0.000     +0.000        -         0/0
   1  Bracket                     4252.690      4252.690     +0.000     0.0%         8/8
   2  Window                         0.000         0.000     +0.000        -         8/8
   3  Cutout                      -323.330      -323.330     +0.000     0.0%       12/12
   4  Corner                        22.398        22.398     -0.000     0.0%       13/13

no divergence found at this tolerance
```

The columns, left to right:

- `ref delta` is what Fusion's step added to the volume, in mm³.
- `our delta` is what the rebuild's step added.
- `error` is their difference.
- `share` is the error as a fraction of what the step itself does.
- `faces r/o` is Fusion's face count against the rebuild's.
- `flags` lists what differs: `volume`, `faces`, `bodies`, `bbox` or `missing`.

Each number can be checked by hand:

- **Step 1.** The L's area is 38.417 × 4.217 + 3.871 × (21.539 − 4.217) = 229.058 mm².
  Times the full width of 18.566 mm, that gives 4252.690 mm³.
- **Step 3.** The window removes 8.613 × 4.217 × 8.902 = 323.330 mm³.
- **Step 4.** A round in an inside corner adds the corner's leftover area, (1 − π/4) r², along
  the width. That is (1 − π/4) × 2.371² × 18.566 = 22.398 mm³.

## When the record is wrong

`bracket-mistake.timeline.json` differs in one field: step 1 says `symmetric_full_length: true`.
The translator obeys the record and sends 9.283 mm as the total width.

```bash
python timeline_to_solidcraft.py examples/bracket/bracket-mistake.timeline.json \
    -o /tmp/mistake.json --verify --per-step
```

```text
step  name                       ref delta     our delta      error    share   faces r/o  flags
   0  Profile                        0.000         0.000     +0.000        -         0/0
   1  Bracket                     4252.690      2126.345  -2126.345    50.0%         8/8  volume,bbox
   2  Window                         0.000         0.000     +0.000        -         8/8  bbox
   3  Cutout                      -323.330      -323.330     +0.000     0.0%       12/12  bbox
   4  Corner                        22.398        11.199    -11.199    50.0%       13/13  volume,bbox

first divergence: step 1
```

![The mistaken rebuild: the same bracket at half the width](images/bracket-mistake.png)

Three things in this table are worth learning to read:

- **The first divergence is the one to fix.** Steps 2 to 4 are flagged too, but only because
  they sit on step 1's narrow part. Fix step 1 and they come right.
- **Step 3 matches its volume and is still flagged.** The window cuts the same volume from a
  narrower part, so only the bounding box shows the difference. A check on volume alone would
  pass this step.
- **Step 4's error is a share of what step 4 does.** Measured against the total part it would
  look negligible, yet the round is half its size.

## Make your own

Edit the dimensions at the top of `make_timeline.py` and run it, or write a record by hand in
the same shape. `render_steps.py` renders the pictures; it needs `solidcraft-cli`. The golden
suite in `golden/run_golden.py` works the same way, and is the place to add a case when you fix
a translation.
