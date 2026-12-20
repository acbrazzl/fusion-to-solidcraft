#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Golden tests for the Fusion->SolidCraft timeline translator.

Each case hand-authors a timeline exactly as ExtractTimeline.py emits it, for a part whose volume
can be computed by hand. The translator builds it and we compare against that analytic value, so a
regression shows up as a number rather than as a part that merely looks plausible.

Includes negative controls: a feature type with no mapping, and a suppressed feature. A translator
that silently "handles" those would be worse than one that admits the gap, so the suite fails if
they come back translated.

    python run_golden.py
"""

import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TRANSLATOR = os.path.join(os.path.dirname(HERE), "timeline_to_solidcraft.py")
sys.path.insert(0, os.path.dirname(HERE))
from timeline_to_solidcraft import find_cli  # noqa: E402

CLI = find_cli()

# The measurement floor. A control cylinder (radius 7.213, height 13.591) measures exactly on
# solidcraft-cli 0.54.0; builds that measured curved faces from a tessellation read about 1e-4
# low, so anything at or below this is the measurement floor, not a translation error.
TOL = 2e-3


def _vol(v):
    """A volume for the results table, to four decimals."""
    return "{:.4f}".format(v)


def sketch_rect(w, h, name="Plate", x0=0.0, y0=0.0):
    c = [[x0, y0], [x0 + w, y0], [x0 + w, y0 + h], [x0, y0 + h]]
    return {
        "name": name,
        "plane": {"name": "XY", "kind": "ConstructionPlane"},
        "curves": [{"type": "line", "construction": False,
                    "start": c[i], "end": c[(i + 1) % 4]} for i in range(4)],
        "constraints": [], "dimensions": [], "profile_count": 1,
    }


def design(name, params, timeline):
    return {"name": name, "id": name, "version": 1, "path": "Golden/" + name,
            "units": "mm", "parameters": params, "timeline": timeline,
            "components": [], "stats": {}}


def case_rounded_plate():
    W, H, T, R = 60.0, 40.0, 12.0, 5.0
    doc = design("RoundedPlate", [
        {"name": "plate_t", "expression": "12 mm", "unit": "mm", "value": 1.2, "comment": ""},
        {"name": "corner_r", "expression": "5 mm", "unit": "mm", "value": 0.5, "comment": ""}], [
        {"index": 0, "name": "Plate", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H)},
        {"index": 1, "name": "Slab", "entity": "ExtrudeFeature", "suppressed": False,
         "distance": {"expression": "plate_t", "value_mm": T}, "operation": "3",
         "profiles": [{"sketch": "Plate", "point": [W / 2, H / 2], "area_mm2": W * H}]},
        {"index": 2, "name": "Edge", "entity": "FilletFeature", "suppressed": False,
         "radius": {"expression": "corner_r", "value_mm": R}, "edge_count": 4,
         "edge_points": [[0, 0, T / 2], [W, 0, T / 2], [W, H, T / 2], [0, H, T / 2]]}])
    vol = W * H * T - 4 * (R * R - math.pi * R * R / 4) * T
    return doc, vol, 3


def case_chamfered_block():
    W, H, T, D = 50.0, 30.0, 20.0, 3.0
    doc = design("ChamferedBlock", [
        {"name": "ch", "expression": "3 mm", "unit": "mm", "value": 0.3, "comment": ""}], [
        {"index": 0, "name": "Plate", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H)},
        {"index": 1, "name": "Slab", "entity": "ExtrudeFeature", "suppressed": False,
         "distance": {"expression": "20 mm", "value_mm": T}, "operation": "3",
         "profiles": [{"sketch": "Plate", "point": [W / 2, H / 2], "area_mm2": W * H}]},
        {"index": 2, "name": "Bevel", "entity": "ChamferFeature", "suppressed": False,
         "distance": {"expression": "ch", "value_mm": D}, "edge_count": 4,
         "edge_points": [[0, 0, T / 2], [W, 0, T / 2], [W, H, T / 2], [0, H, T / 2]]}])
    vol = W * H * T - 4 * (D * D / 2) * T
    return doc, vol, 3


def case_shelled_box():
    S, T, TH = 40.0, 30.0, 2.0
    doc = design("ShelledBox", [
        {"name": "wall", "expression": "2 mm", "unit": "mm", "value": 0.2, "comment": ""}], [
        {"index": 0, "name": "Plate", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(S, S)},
        {"index": 1, "name": "Slab", "entity": "ExtrudeFeature", "suppressed": False,
         "distance": {"expression": "30 mm", "value_mm": T}, "operation": "3",
         "profiles": [{"sketch": "Plate", "point": [S / 2, S / 2], "area_mm2": S * S}]},
        {"index": 2, "name": "Shell1", "entity": "ShellFeature", "suppressed": False,
         "thickness": {"expression": "wall", "value_mm": TH},
         "face_count": 1, "face_points": [[S / 2, S / 2, T]]}])
    inner = (S - 2 * TH) ** 2 * (T - TH)
    return doc, S * S * T - inner, 3


def case_parametric_rebuild():
    """The point of the whole exercise: the rebuilt part must still be driven by parameters."""
    W, H = 50.0, 25.0
    doc = design("ParametricPlate", [
        {"name": "thk", "expression": "8 mm", "unit": "mm", "value": 0.8, "comment": ""}], [
        {"index": 0, "name": "Plate", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H)},
        {"index": 1, "name": "Slab", "entity": "ExtrudeFeature", "suppressed": False,
         "distance": {"expression": "thk", "value_mm": 8.0}, "operation": "3",
         "profiles": [{"sketch": "Plate", "point": [W / 2, H / 2], "area_mm2": W * H}]}])
    return doc, W * H * 8.0, 2


def case_negative_controls():
    """A feature with no mapping and a suppressed one must both be reported, not absorbed."""
    W, H = 30.0, 20.0
    doc = design("NegativeControls", [], [
        {"index": 0, "name": "Plate", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H)},
        {"index": 1, "name": "Slab", "entity": "ExtrudeFeature", "suppressed": False,
         "distance": {"expression": "10 mm", "value_mm": 10.0}, "operation": "3",
         "profiles": [{"sketch": "Plate", "point": [W / 2, H / 2], "area_mm2": W * H}]},
        {"index": 2, "name": "Loft1", "entity": "LoftFeature", "suppressed": False},
        {"index": 3, "name": "Fillet_off", "entity": "FilletFeature", "suppressed": True,
         "radius": {"expression": "2 mm", "value_mm": 2.0},
         "edge_points": [[0, 0, 5]], "edge_count": 1}])
    return doc, W * H * 10.0, 2  # only sketch+extrude should translate



def case_constrained_sketch():
    """Re-applying Fusion's constraints must not change the solid, or over-constrain it."""
    W, H, T = 45.0, 25.0, 10.0
    sk = sketch_rect(W, H)
    # Tokens are what tie a constraint back to its curves; Fusion supplies them per entity.
    for i, c in enumerate(sk["curves"]):
        c["token"] = "tok%d" % i
    sk["constraints"] = [
        {"type": "parallel", "refs": ["tok0", "tok2"]},
        {"type": "parallel", "refs": ["tok1", "tok3"]},
        {"type": "equal", "refs": ["tok0", "tok2"]},
    ]
    sk["dimensions"] = [
        {"type": "linear", "expression": "plate_w", "value_mm": W, "refs": ["tok0"]},
    ]
    doc = design("ConstrainedSketch", [
        {"name": "plate_w", "expression": "45 mm", "unit": "mm", "value": 4.5, "comment": ""}], [
        {"index": 0, "name": "Plate", "entity": "Sketch", "suppressed": False, "sketch": sk},
        {"index": 1, "name": "Slab", "entity": "ExtrudeFeature", "suppressed": False,
         "distance": {"expression": "10 mm", "value_mm": T}, "operation": "3",
         "profiles": [{"sketch": "Plate", "point": [W / 2, H / 2], "area_mm2": W * H}]}])
    return doc, W * H * T, 2


def extrude(index, w, h, dist, **kw):
    st = {"index": index, "name": "Pad%d" % index, "entity": "ExtrudeFeature",
          "suppressed": False, "operation": "3",
          "distance": {"expression": "%g mm" % dist, "value_mm": dist}, "profile_count": 1,
          "profiles": [{"sketch": "Base", "point": [w / 2, h / 2], "area_mm2": w * h}]}
    st.update(kw)
    return st


# The shapes below use invented, deliberately irregular dimensions. Each case's answer is
# derived by hand from these constants.

def case_symmetric_slab():
    """Fusion's symmetric distance is per side. Read as a total, this builds half as thick."""
    W, H, D = 32.817, 19.763, 3.193
    doc = design("SymmetricSlab", [], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H, name="Base")},
        extrude(1, W, H, D, extent_type="2", symmetric_full_length=False)])
    return doc, W * H * 2 * D, 2, {"z": (-D, D)}


def case_offset_start():
    """An offset start keeps the volume and moves the solid: only the box can see it."""
    W, H, OFF, D = 27.613, 15.287, 3.627, 8.461
    doc = design("OffsetStart", [], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H, name="Base")},
        extrude(1, W, H, D, start_definition="OffsetStartDefinition",
                start_offset={"expression": "%g mm" % OFF, "value_mm": OFF})])
    return doc, W * H * D, 2, {"z": (OFF, OFF + D)}


def case_face_extrude():
    """An extrude whose profile is a model face, recorded as a point on the face."""
    W, H, T, D = 27.613, 15.287, 8.461, 3.457
    doc = design("FaceExtrude", [], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H, name="Base")},
        extrude(1, W, H, T),
        {"index": 2, "name": "Boss", "entity": "ExtrudeFeature", "suppressed": False,
         "operation": "0", "distance": {"expression": "%g mm" % D, "value_mm": D},
         "profile_count": 1, "profiles_unmapped": [{"type": "BRepFace"}],
         "profile_faces": [{"point": [W / 2, H / 2, T], "area_mm2": W * H,
                            "normal": [0.0, 0.0, 1.0]}]}])
    return doc, W * H * (T + D), 3, {"z": (0.0, T + D)}


def case_draft_hinge():
    """A draft hinged on its recorded neutral plane (the top face here, not XY). The wall
    keeps its size at the hinge, so the wedge of material, 1/2 h^2 tan(a) per unit depth,
    is added below it. Hinged on XY instead, the same draft removes that wedge."""
    W, H, T, A = 33.341, 21.683, 11.729, 3.719
    doc = design("DraftHinge", [], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H, name="Base")},
        extrude(1, W, H, T),
        {"index": 2, "name": "Taper", "entity": "DraftFeature", "suppressed": False,
         "angle": {"expression": "%g deg" % A}, "face_points": [[W, H / 2, T / 2]],
         "neutral_point": [W / 2, H / 2, T], "neutral_normal": [0.0, 0.0, 1.0]}])
    wedge = 0.5 * T * T * math.tan(math.radians(A)) * H
    return doc, W * H * T + wedge, 3, {"z": (0.0, T)}


def case_off_xy_profile():
    """Two regions on a YZ sketch; only the second is extruded. The record carries the profile
    point the way extractors up to SCHEMA 16 wrote it on a non-XY sketch (transformed twice), so
    only a pick taken from the sketch-frame centroid finds the right region."""
    S, U0, U1, D = 11.729, 23.417, 41.338, 3.546
    sk = sketch_rect(S, S, name="Base")
    b = [[U0, 0.0], [U1, 0.0], [U1, S], [U0, S]]
    sk["curves"] += [{"type": "line", "construction": False, "start": b[i], "end": b[(i + 1) % 4]}
                     for i in range(4)]
    sk["plane"] = {"name": "YZ", "kind": "ConstructionPlane"}
    sk["profile_count"] = 2
    u, v = (U0 + U1) / 2, S / 2
    doc = design("OffXYProfile", [], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False, "sketch": sk},
        {"index": 1, "name": "Pad", "entity": "ExtrudeFeature", "suppressed": False,
         "operation": "3", "distance": {"expression": "%g mm" % D, "value_mm": D},
         "profile_count": 1,
         "profiles": [{"sketch": "Base", "point": [-v, 0.0],
                       "centroid_model": [u, v, 0.0], "area_mm2": (U1 - U0) * S}]}])
    return doc, (U1 - U0) * S * D, 2


def case_ring_profile():
    """A ring's centroid lies in its hole. Picked by that point, the extrude takes the disc
    inside; picked by the curves of its outer loop, it takes the ring."""
    RO, RI, D = 13.591, 5.273, 4.118
    sk = {"name": "Base", "plane": {"name": "XY", "kind": "ConstructionPlane"},
          "curves": [{"type": "circle", "construction": False, "center": [0.0, 0.0],
                      "radius_mm": RO, "token": "rim"},
                     {"type": "circle", "construction": False, "center": [0.0, 0.0],
                      "radius_mm": RI, "token": "bore"}],
          "constraints": [], "dimensions": [], "profile_count": 2}
    doc = design("RingProfile", [], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False, "sketch": sk},
        {"index": 1, "name": "Pad", "entity": "ExtrudeFeature", "suppressed": False,
         "operation": "3", "distance": {"expression": "%g mm" % D, "value_mm": D},
         "profile_count": 1,
         "profiles": [{"sketch": "Base", "point": [0.0, 0.0], "centroid_sketch": [0.0, 0.0],
                       "area_mm2": math.pi * (RO * RO - RI * RI),
                       "loops": [{"outer": True, "curves": ["rim"]},
                                 {"outer": False, "curves": ["bore"]}]}]}])
    return doc, math.pi * (RO * RO - RI * RI) * D, 2


def case_from_face_boss():
    """A boss that starts on the block's top face (From Object), from a sketch on XY. Dropped,
    the start puts the boss inside the block, where a join adds nothing."""
    W, H, T = 26.437, 17.281, 6.153
    X0, Y0, BW, BH, D = 7.213, 5.831, 5.719, 4.367, 3.389
    doc = design("FromFaceBoss", [], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H, name="Base")},
        extrude(1, W, H, T),
        {"index": 2, "name": "Stud", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(BW, BH, name="Stud", x0=X0, y0=Y0)},
        {"index": 3, "name": "Boss", "entity": "ExtrudeFeature", "suppressed": False,
         "operation": "0", "distance": {"expression": "%g mm" % D, "value_mm": D},
         "profile_count": 1, "start_definition": "FromEntityStartDefinition",
         "start_point": [W / 2, H / 2, T],
         "profiles": [{"sketch": "Stud", "point": [X0 + BW / 2, Y0 + BH / 2],
                       "area_mm2": BW * BH}]}])
    return doc, W * H * T + BW * BH * D, 4, {"z": (0.0, T + D)}


def case_targeted_cut():
    """Two separate blocks and one slot cut across both, recorded as acting on the right-hand
    block only. Without targets the slot goes through both."""
    W, H, T, GAP = 14.273, 9.617, 5.481, 21.346
    SX0, SX1, SY0, SH = -2.137, 37.758, 3.166, 3.118
    right = sketch_rect(W, H, name="Right", x0=GAP)
    doc = design("TargetedCut", [], [
        {"index": 0, "name": "Left", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(W, H, name="Left")},
        extrude(1, W, H, T, result_bodies=["Slab"],
                profiles=[{"sketch": "Left", "point": [W / 2, H / 2]}]),
        {"index": 2, "name": "Right", "entity": "Sketch", "suppressed": False, "sketch": right},
        extrude(3, W, H, T, result_bodies=["Tile"],
                profiles=[{"sketch": "Right", "point": [GAP + W / 2, H / 2]}]),
        {"index": 4, "name": "Slot", "entity": "Sketch", "suppressed": False,
         "sketch": sketch_rect(SX1 - SX0, SH, name="Slot", x0=SX0, y0=SY0)},
        extrude(5, SX1 - SX0, SH, T, operation="1", participant_bodies=["Tile"],
                profiles=[{"sketch": "Slot", "point": [(SX0 + SX1) / 2, SY0 + SH / 2]}])])
    # The slot spans the right-hand block from GAP to GAP + W (it runs past both ends).
    return doc, 2 * W * H * T - W * SH * T, 6


def case_driven_width():
    """A width held by a horizontal dimension between two sketch points, driven by a parameter.
    Changing the parameter must change the part; with the dimension dropped, nothing moves."""
    W, H, T, W2 = 24.163, 11.437, 3.287, 29.517
    sk = sketch_rect(W, H, name="Base")
    for i, c in enumerate(sk["curves"]):
        c["token"] = "e%d" % i
        c["point_tokens"] = {"start": "v%d" % i, "end": "v%d" % ((i + 1) % 4)}
    sk["constraints"] = [{"type": "horizontal", "refs": ["e0"]},
                         {"type": "horizontal", "refs": ["e2"]},
                         {"type": "vertical", "refs": ["e1"]},
                         {"type": "vertical", "refs": ["e3"]}]
    sk["dimensions"] = [
        {"type": "linear", "orientation": "horizontal", "expression": "span",
         "value_mm": W, "refs": ["v0", "v1"], "is_driving": True},
        {"type": "linear", "orientation": "vertical", "expression": "%g mm" % H,
         "value_mm": H, "refs": ["v1", "v2"], "is_driving": True}]
    doc = design("DrivenWidth", [
        {"name": "span", "expression": "%g mm" % W, "unit": "mm", "value": W / 10,
         "comment": ""}], [
        {"index": 0, "name": "Base", "entity": "Sketch", "suppressed": False, "sketch": sk},
        extrude(1, W, H, T)])
    return doc, W * H * T, 2, {"constraints": True,
                               "param": ("span", "%g mm" % W2, W2 * H * T)}


CASES = [case_rounded_plate, case_chamfered_block, case_shelled_box,
         case_parametric_rebuild, case_negative_controls,
         case_constrained_sketch, case_symmetric_slab, case_offset_start,
         case_face_extrude, case_draft_hinge, case_off_xy_profile,
         case_ring_profile, case_from_face_boss, case_targeted_cut, case_driven_width]


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=300)


def measure(path):
    p = run([CLI, "eval", os.path.abspath(path)])
    txt = (p.stdout or "").strip()
    if not txt.startswith("{"):
        return None, (p.stderr or p.stdout or "no output").strip()
    d = json.loads(txt)
    return d, None


def main():
    if not os.path.exists(CLI):
        sys.exit("solidcraft-cli not found at " + CLI)

    print("{:<20} {:>14} {:>14} {:>10}  {}".format(
        "case", "expected", "built", "drift", "result"))
    print("-" * 78)

    failures = []
    for fn in CASES:
        got_case = fn()
        doc, expected_vol, expected_steps = got_case[:3]
        # Optional: where the solid must sit. Volume alone cannot see a feature built in the
        # wrong place, so a case that tests placement states its z extent too.
        where = got_case[3] if len(got_case) > 3 else {}
        name = doc["name"]
        tj = os.path.join(HERE, name + ".timeline.json")
        sj = os.path.join(HERE, name + ".json")
        with open(tj, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)

        argv = [sys.executable, TRANSLATOR, tj, "-o", sj]
        if name == "ConstrainedSketch" or where.get("constraints"):
            argv.append("--constraints")
        p = run(argv)
        if p.returncode != 0:
            failures.append((name, "translator failed: " + (p.stderr or "")))
            print("{:<20} {:>14} {:>14} {:>10}  TRANSLATOR FAILED".format(name, "-", "-", "-"))
            continue

        with open(os.path.splitext(sj)[0] + ".coverage.json", encoding="utf-8") as fh:
            cov = json.load(fh)

        if cov["steps_translated"] != expected_steps:
            failures.append((name, "translated {} steps, expected {}".format(
                cov["steps_translated"], expected_steps)))

        # Every parameter the translator sends must be one the command knows: an unknown one is
        # ignored, and the case would then test something else (docs/LESSONS.md, lesson 21).
        strict = run([CLI, "run", os.path.abspath(sj), "--param-check", "strict", "--quiet"])
        if strict.returncode != 0:
            failures.append((name, "strict parameter check: " + (strict.stderr or "").strip()))

        d, err = measure(sj)
        if err:
            failures.append((name, "build failed: " + err))
            print("{:<20} {:>14} {:>14} {:>10}  BUILD FAILED".format(name, _vol(expected_vol), "-", "-"))
            continue

        got = d["total"]["volume_mm3"]
        drift = abs(got - expected_vol) / expected_vol
        ok = drift <= TOL
        if not ok:
            failures.append((name, "volume drift {:.3e} over tolerance".format(drift)))
        if "z" in where:
            zs = [(b["bbox"]["min"][2], b["bbox"]["max"][2]) for b in d.get("bodies") or []]
            z = (min(a for a, _ in zs), max(b for _, b in zs)) if zs else None
            if z is None or max(abs(z[0] - where["z"][0]), abs(z[1] - where["z"][1])) > 1e-6:
                ok = False
                failures.append((name, "z extent {} where {} was expected".format(z, where["z"])))
        print("{:<20} {:>14} {:>14} {:>10.2e}  {}".format(
            name, _vol(expected_vol), _vol(got), drift, "pass" if ok else "FAIL"))
        # Optional: a parameter change the part must follow.
        if "param" in where:
            pname, pexpr, pvol = where["param"]
            p = run([CLI, "eval", os.path.abspath(sj), "--param", "{}={}".format(pname, pexpr)])
            txt = (p.stdout or "").strip()
            pgot = json.loads(txt)["total"]["volume_mm3"] if txt.startswith("{") else None
            pok = pgot is not None and abs(pgot - pvol) / pvol <= TOL
            if not pok:
                failures.append((name, "{} = {}: built {} where {} was expected".format(
                    pname, pexpr, pgot, pvol)))
            print("  {} = {:<14} {:>14} {:>14} {:>10}  {}".format(
                pname, pexpr, _vol(pvol), "-" if pgot is None else _vol(pgot), "",
                "pass" if pok else "FAIL"))

    # The parametric case must actually rebuild when the parameter changes.
    print("\nparametric rebuild check")
    sj = os.path.join(HERE, "ParametricPlate.json")
    bump = os.path.join(HERE, "_bump.json")
    with open(bump, "w", encoding="utf-8") as fh:
        json.dump({"commands": [{"command": "parameters.change",
                                 "params": {"name": "thk", "expression": "20 mm"}}]}, fh)
    out = os.path.join(HERE, "_bumped.json")
    run([CLI, "run", os.path.abspath(sj), "--quiet", "--save", os.path.abspath(out)])
    run([CLI, "run", os.path.abspath(bump), "--in", os.path.abspath(out),
         "--quiet", "--save", os.path.abspath(out)])
    d, err = measure(out)
    want = 50.0 * 25.0 * 20.0
    if err or not d:
        failures.append(("ParametricPlate", "rebuild failed: " + str(err)))
        print("  FAILED: {}".format(err))
    else:
        got = d["total"]["volume_mm3"]
        ok = abs(got - want) / want <= TOL
        print("  thk 8mm -> 20mm: expected {:.1f}, got {:.4f}  {}".format(
            want, got, "pass" if ok else "FAIL"))
        if not ok:
            failures.append(("ParametricPlate", "rebuild gave {} not {}".format(got, want)))

    print("\n" + "=" * 78)
    if failures:
        print("{} FAILURE(S)".format(len(failures)))
        for n, why in failures:
            print("  {}: {}".format(n, why))
        return 1
    print("all golden cases pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
