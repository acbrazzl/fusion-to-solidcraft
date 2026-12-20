# What is supported, and what is tested

This page says which versions of each piece have actually been run together, and which are
expected to work but have not been tried. "Tested" means the test named in the right-hand
column was run on that version and passed. Anything else is untested, whatever it looks like.

## Record versions (`SCHEMA`)

`ExtractTimeline` writes a `SCHEMA` number into every record and bumps it whenever the recorded
shape changes. A re-run upgrades older records in place. The translator reads every version
below; older records simply lack the fields added later, and the translator works with what is
there.

| SCHEMA | Adds | Without it | Status |
|---|---|---|---|
| below 11 | sketch curves, features, parameters | sketch points have no identity, so no linear dimension can be rebuilt | translated; re-extract to get dimensions |
| 11 – 16 | sketch point identities (from 11), then over several versions per-step measurements and rolled-back reads of consumed edges and faces | | produced by real Fusion runs |
| 17 | driving/driven flag on dimensions, sketch text, the solids a feature acts on, symmetric "full length", faces counted per step, profile points in sketch coordinates | driven dimensions over-constrain sketches; text profiles are lost; picks off the XY plane miss | tested against stand-in Fusion objects only |
| 18 | profile loops as curves, tangent-chain flag per edge set, orientation of linear dimensions, the solids a feature leaves, start planes, start faces read rolled back | rings pick their hole; chains that are off are rounded too far; point-to-point dimensions are dropped; cuts reach every solid; object starts are refused | tested against stand-in Fusion objects only |

The extractor's readers for SCHEMA 17 and 18 are covered by `tests/test_extractor.py`. Those tests
prove what each reader records from a given API answer. They cannot prove what Fusion answers, so
a run on real designs is still owed for both versions.

## solidcraft-cli

The translator relies on these command parameters, all present in the version tested:
`convention: legacy_per_side`, `start_offset`, `from`, `faces`, `targets`, `body_name` and
`profiles: [{curves}]` on `solid.extrude`; `tangent_chain` on `solid.fillet` and `solid.chamfer`;
`neutral` on `solid.draft`; `sketch.text`; and the `horizontal`/`vertical` dimension types.

| Version | Platform | Status | How |
|---|---|---|---|
| 0.54.0 | Linux x86-64 | tested | unit tests, golden suite (15 cases, parametric rebuild, strict parameter check), worked example |
| before 0.40 | any | not supported | a different kernel; findings from it need re-testing |
| 0.40 – 0.53 | any | untested | |
| after 0.54.0 | any | untested | |

The golden suite builds every case with `--param-check strict`, so a CLI that renames or drops
one of the parameters above fails it loudly instead of building a different part.

## Fusion

The two Fusion scripts use only Fusion's public Python API. They are not pinned to a Fusion
release.

| Piece | Status |
|---|---|
| `ExportAllDesigns` | run on real hubs |
| `ExtractTimeline` up to SCHEMA 16 | run on real designs |
| `ExtractTimeline` SCHEMA 17 and 18 additions | stand-in tests only; not yet run in Fusion |

## Python and operating systems

| Piece | Status |
|---|---|
| Python 3.13, Linux x86-64 | tested: unit tests, golden suite, worked example |
| Python 3.12, Linux (CI) | tested on every pull request: unit tests, byte-compilation, `--help` of every script |
| Python 3.9 – 3.11 | intended to work (no newer syntax is used); untested |
| Windows and macOS, outside Fusion | untested. On Windows the CLI is looked up on `PATH` and then under `Program Files\SolidCraft` |

## Reporting a result

When you run a version marked untested, a short note helps others. Open an issue with the
versions, which tests or designs you ran, and the outcome. A golden-suite run is the most useful
evidence because it needs no private designs.
