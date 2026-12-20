#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Judge a rebuilt timeline step by step against Fusion's own per-step measurements.

    python stepcheck.py part.timeline.json part.steps.json
    python timeline_to_solidcraft.py part.timeline.json --verify --per-step   (does both)

The reference is the `state` ExtractTimeline records after every step (MEASURE_EACH_STEP). The
rebuild's states come from building the translated script cut at each step
(`per_step_states` in timeline_to_solidcraft.py).

Four rules, each learned from a rebuild that passed a weaker check:

1. Compare what each step ADDS, not the running total. Two errors of equal size and opposite
   sign cancel in the total, and both steps then read as exact.
2. Judge a step's error against that step's own contribution. A few mm3 is invisible against a
   large solid and can be a tenth of the feature that made it.
3. Volume is blind to topology and to position. Compare face count, solid count and the bounding
   box as well: a feature built at the wrong height keeps its volume and moves the box; a rebuild
   can match volume for many steps while carrying far more faces than the original.
4. Report the FIRST divergence. A step built on a wrong solid produces confident wrong
   diagnoses; fix the earliest one and re-measure before reading anything after it.

The verdicts are a floor, not the whole answer: the table also ranks every step by its share,
because a threshold hides whatever sits just under it.
"""

import argparse
import json
import sys

# A step is off when its error exceeds both of these. ABS_FLOOR_MM3 is below anything a real
# mistranslation costs; REL is the tessellation floor of a step's own curved content (a plain
# cylinder reads about 1.1e-4 under its analytic volume), with margin.
ABS_FLOOR_MM3 = 1e-2
REL = 1e-3
BBOX_TOL_MM = 1e-2


def reference_states(doc):
    """Per-step reference measurements from an ExtractTimeline document."""
    out = []
    for st in doc.get("timeline", []):
        m = st.get("state")
        if not m:
            continue
        out.append({"index": st.get("index"), "name": st.get("name"),
                    "volume_mm3": m.get("volume_mm3") or 0.0,
                    "faces": m.get("faces"),
                    "bodies": m.get("solid_bodies"),
                    "bbox": m.get("bbox_mm")})
    return out


def _bbox_gap(a, b):
    if not a or not b or None in a or None in b:
        return None
    return max(abs(x - y) for p, q in zip(a, b) for x, y in zip(p, q))


def compare(ref, ours, abs_floor=ABS_FLOOR_MM3, rel=REL, bbox_tol=BBOX_TOL_MM):
    """-> (rows, index of the first divergence or None). One row per reference step."""
    mine = {s["index"]: s for s in ours}
    rows, first = [], None
    prev_ref = prev_ours = 0.0
    cumulative = 0.0
    for r in ref:
        o = mine.get(r["index"])
        row = {"index": r["index"], "name": r.get("name"), "flags": [],
               "ref_volume_mm3": r["volume_mm3"]}
        if o is None or o.get("volume_mm3") is None:
            # Not built, not translated, or cut off. A gap is a divergence, never a skip.
            row["flags"].append("missing")
            row["why"] = (o or {}).get("error") or "no rebuilt state for this step"
            rows.append(row)
            if first is None:
                first = r["index"]
            continue
        d_ref = r["volume_mm3"] - prev_ref
        d_ours = o["volume_mm3"] - prev_ours
        err = d_ours - d_ref
        cumulative = o["volume_mm3"] - r["volume_mm3"]
        row.update(our_volume_mm3=o["volume_mm3"], ref_delta_mm3=d_ref, our_delta_mm3=d_ours,
                   error_mm3=err, cumulative_error_mm3=cumulative,
                   share=(abs(err) / abs(d_ref)) if abs(d_ref) > abs_floor else None,
                   ref_faces=r.get("faces"), our_faces=o.get("faces"))
        if abs(err) > max(abs_floor, rel * abs(d_ref)):
            row["flags"].append("volume")
        if r.get("faces") is not None and o.get("faces") is not None \
                and r["faces"] != o["faces"]:
            row["flags"].append("faces")
        if r.get("bodies") is not None and o.get("bodies") is not None \
                and r["bodies"] != o["bodies"]:
            row["flags"].append("bodies")
        gap = _bbox_gap(r.get("bbox"), o.get("bbox"))
        if gap is not None:
            row["bbox_gap_mm"] = gap
            if gap > bbox_tol:
                row["flags"].append("bbox")
        if row["flags"] and first is None:
            first = r["index"]
        rows.append(row)
        prev_ref, prev_ours = r["volume_mm3"], o["volume_mm3"]
    return rows, first


def _num(v, sign=False):
    """A volume for the table, to a thousandth of a cubic millimeter."""
    return format(v, "+.3f" if sign else ".3f")


def table(rows, first):
    """The per-step table, then the steps ranked by their own share of error."""
    lines = ["{:>4}  {:<22} {:>13} {:>13} {:>10} {:>8} {:>11}  {}".format(
        "step", "name", "ref delta", "our delta", "error", "share", "faces r/o", "flags")]
    for r in rows:
        if "missing" in r["flags"]:
            lines.append("{:>4}  {:<22} MISSING: {}".format(r["index"], r.get("name") or "",
                                                           r.get("why", "")))
            continue
        share = "{:.1%}".format(r["share"]) if r.get("share") is not None else "-"
        faces = "{}/{}".format("-" if r.get("ref_faces") is None else r["ref_faces"],
                               "-" if r.get("our_faces") is None else r["our_faces"])
        lines.append("{:>4}  {:<22} {:>13} {:>13} {:>10} {:>8} {:>11}  {}".format(
            r["index"], r.get("name") or "", _num(r["ref_delta_mm3"]), _num(r["our_delta_mm3"]),
            _num(r["error_mm3"], sign=True), share, faces, ",".join(r["flags"])))
    ranked = sorted((r for r in rows if r.get("share") is not None),
                    key=lambda r: -r["share"])[:5]
    if ranked:
        lines.append("")
        lines.append("largest share of error against what the step itself does:")
        for r in ranked:
            lines.append("  step {:>3}  {:.2%}  ({:+.4f} mm3)".format(
                r["index"], r["share"], r["error_mm3"]))
    lines.append("")
    lines.append("first divergence: step {}".format(first) if first is not None
                 else "no divergence found at this tolerance")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("timeline", help="the .timeline.json ExtractTimeline wrote")
    ap.add_argument("ours", help="per-step states of the rebuild (JSON list)")
    ap.add_argument("--json", action="store_true", help="print the rows as JSON")
    args = ap.parse_args()
    with open(args.timeline, encoding="utf-8") as fh:
        ref = reference_states(json.load(fh))
    with open(args.ours, encoding="utf-8") as fh:
        ours = json.load(fh)
    if not ref:
        sys.exit("the timeline carries no per-step state: re-extract with MEASURE_EACH_STEP on")
    rows, first = compare(ref, ours)
    print(json.dumps({"rows": rows, "first_divergence": first}, indent=2) if args.json
          else table(rows, first))
    return 0 if first is None else 1


if __name__ == "__main__":
    sys.exit(main())
