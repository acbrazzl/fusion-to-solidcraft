#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Translate a Fusion timeline (from ExtractTimeline.py) into a SolidCraft command script.

This is the part that makes a migrated part *editable* rather than a frozen solid. A STEP import
gives you geometry; this gives you the recipe -- parameters, sketches, and features that still
rebuild when you change a dimension.

    python timeline_to_solidcraft.py part.timeline.json -o part.json
    python timeline_to_solidcraft.py ~/fusion-to-solidcraft/timeline --all   translate a whole tree
    python timeline_to_solidcraft.py part.timeline.json --verify      build it and report measures

Every step is either translated or recorded as untranslated with a reason. Nothing is dropped
quietly: a half-migrated part that claims to be whole is worse than one that admits the gap.
"""

import argparse
import json
import re
import os
import shutil
import subprocess
import sys

# Every default folder lives under one root, so a first run needs no settings at all. Set
# FUSION_TO_SOLIDCRAFT_HOME to put it somewhere else.
ROOT = os.path.expanduser(os.environ.get("FUSION_TO_SOLIDCRAFT_HOME", "~/fusion-to-solidcraft"))


def find_cli():
    """Locate solidcraft-cli: $SOLIDCRAFT_CLI, then PATH, then the Windows install folder.

    Set SOLIDCRAFT_CLI to the full path of the binary to use one that is not on PATH."""
    env = os.environ.get("SOLIDCRAFT_CLI")
    if env and os.path.exists(env):
        return env
    exe = "solidcraft-cli.exe" if os.name == "nt" else "solidcraft-cli"
    found = shutil.which(exe) or shutil.which("solidcraft-cli")
    if found:
        return found
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432")):
            p = os.path.join(base or "", "SolidCraft", exe)
            if base and os.path.exists(p):
                return p
    return exe  # let the OS report it, with a name the user recognizes


DEFAULT_CLI = find_cli()


# Fusion's FeatureOperations enum arrives as a number; these are its documented values.
OPERATION = {
    "0": "join", "1": "cut", "2": "intersect", "3": "new", "4": "new",
    "JoinFeatureOperation": "join", "CutFeatureOperation": "cut",
    "IntersectFeatureOperation": "intersect", "NewBodyFeatureOperation": "new",
    "NewComponentFeatureOperation": "new",
}

# FeatureExtentTypes.
EXTENT = {"0": "one_side", "1": "two_sides", "2": "symmetric"}

ORIGIN_PLANES = {"XY", "XZ", "YZ"}

# The origin planes expressed as frames, so a sketch's plane can be reasoned about uniformly.
PLANE_FRAMES = {
    "XY": {"origin": [0, 0, 0], "x_dir": [1, 0, 0], "y_dir": [0, 1, 0]},
    "XZ": {"origin": [0, 0, 0], "x_dir": [1, 0, 0], "y_dir": [0, 0, 1]},
    "YZ": {"origin": [0, 0, 0], "x_dir": [0, 1, 0], "y_dir": [0, 0, 1]},
}

# Fusion stores lengths in centimeters; everything written here is millimeters.
CM_UNITS = {"cm"}
UNITS = {"mm", "cm", "m", "in", "ft", "deg", "rad"}


def order_parameters(params):
    """Define parameters before whatever uses them.

    Fusion lists user parameters in creation order, which is not dependency order -- a design can
    define "length = cutOut * 2" before "cutOut" exists. Emitting that order verbatim fails on the
    first forward reference, so sort dependencies first and leave genuine cycles in their original
    place for the engine to reject with its own message.
    """
    by_name = {p["name"]: p for p in params if p.get("name")}
    ordered, state = [], {}

    def visit(name):
        if state.get(name) == "done":
            return
        if state.get(name) == "visiting":
            return  # a cycle: leave it, the expression engine will report it properly
        state[name] = "visiting"
        p = by_name[name]
        for tok in re.findall(r"\b[A-Za-z_]\w*\b", p.get("expression") or ""):
            if tok in by_name and tok != name:
                visit(tok)
        state[name] = "done"
        ordered.append(p)

    for p in params:
        if p.get("name"):
            visit(p["name"])
    return ordered



class Skip(Exception):
    """This step cannot be rebuilt faithfully; say why rather than emit something wrong.

    An optional second argument is a dict of facts worth keeping in the coverage record."""

    def __init__(self, reason, detail=None):
        super().__init__(reason)
        self.detail = detail or {}


def expr(v, default=None):
    """Prefer Fusion's expression over its number: the expression is what stays parametric."""
    if isinstance(v, dict):
        e = v.get("expression")
        if e:
            return e
        mm = v.get("value_mm")
        if mm is not None:
            return "{} mm".format(round(mm, 9))
    return default


def op_of(step, default="auto"):
    o = step.get("operation")
    return OPERATION.get(str(o), default) if o is not None else default


# ---------------------------------------------------------------------------
# sketches
# ---------------------------------------------------------------------------

def plane_frame(sk):
    """Rebuild a sketch's plane from its own coordinate frame.

    Most sketches in real designs sit on construction planes or faces rather than on XY/XZ/YZ,
    and their identity cannot be carried across. Their *frame* can: Fusion's sketch transform is
    sketch space to model space, so its axes and origin define the plane directly, and the target
    accepts a plane given that way. This is what rescues the majority of real sketches.

    Fusion's matrix is row-major with the translation in the last column, and its lengths are in
    centimeters.
    """
    t = sk.get("transform")
    if not t or len(t) < 12:
        return None
    x_dir = [t[0], t[4], t[8]]
    y_dir = [t[1], t[5], t[9]]
    origin = [t[3] * 10.0, t[7] * 10.0, t[11] * 10.0]
    # A degenerate frame would silently place the sketch somewhere arbitrary.
    for v in (x_dir, y_dir):
        if sum(c * c for c in v) < 0.5:
            return None
    return {"origin": [round(c, 9) for c in origin],
            "x_dir": [round(c, 9) for c in x_dir],
            "y_dir": [round(c, 9) for c in y_dir]}


def emit_sketch(step, out, ctx):
    sk = step.get("sketch") or {}
    plane = (sk.get("plane") or {}).get("name")
    if plane in ORIGIN_PLANES:
        spec = plane
    else:
        spec = plane_frame(sk)
        if spec is None:
            raise Skip(
                "sketch is on {} and carries no usable coordinate frame".format(
                    plane or "an unnamed plane"))

    out.append({"command": "sketch.create", "params": {"plane": spec}})

    curves = sk.get("curves") or []
    if not curves:
        raise Skip("sketch has no readable curves")

    made = 0
    unsupported = {}
    # SolidCraft names sketch curves predictably and per type -- l1, l2 for lines, c1 for
    # circles, a1 for arcs -- and addresses their points as "l1.start", "c1.center". Counting
    # as we emit therefore tells us the id of every curve without having to read anything back,
    # which is what lets a constraint be written in the same script that creates its operands.
    seq = {"line": 0, "circle": 0, "arc": 0}
    prefix = {"line": "l", "circle": "c", "arc": "a"}
    ids = {}  # Fusion entity token -> SolidCraft curve id

    for c in curves:
        kind = c.get("type")
        cons = bool(c.get("construction"))
        try:
            if kind == "line" and c.get("start") and c.get("end"):
                out.append({"command": "sketch.line",
                            "params": {"points": [c["start"], c["end"]], "construction": cons}})
            elif kind == "circle" and c.get("center") and c.get("radius_mm") is not None:
                out.append({"command": "sketch.circle.center",
                            "params": {"center": c["center"], "radius": c["radius_mm"],
                                       "construction": cons}})
            elif kind == "arc" and c.get("center") and c.get("start") and c.get("end"):
                out.append({"command": "sketch.arc.center_point",
                            "params": {"center": c["center"], "start": c["start"],
                                       "end": c["end"], "construction": cons}})
            elif kind in ("fitted_spline", "fixed_spline", "control_spline") and c.get("points"):
                pts = [p for p in c["points"] if p]
                if len(pts) < 2:
                    raise ValueError("too few points")
                out.append({"command": "sketch.spline.fit_point",
                            "params": {"points": pts, "construction": cons}})
            elif kind == "ellipse" and c.get("center"):
                raise ValueError("ellipse needs major/minor axes that were not captured")
            else:
                raise ValueError("no mapping")
            made += 1
            if kind in seq:
                seq[kind] += 1
                cid = "{}{}".format(prefix[kind], seq[kind])
                tok = c.get("token")
                if tok:
                    ids[tok] = cid
                # A linear dimension is attached to sketch points. SolidCraft addresses a
                # curve's points as "l1.start", "c1.center"; the first curve to own a point
                # names it, since curves that meet share the point.
                for key, ptok in (c.get("point_tokens") or {}).items():
                    if ptok and ptok not in ids:
                        ids[ptok] = "{}.{}".format(cid, key)
        except Exception as e:
            unsupported[kind] = unsupported.get(kind, 0) + 1
            del e

    if not made:
        raise Skip("no curve in this sketch could be translated ({})".format(
            ", ".join("{}x{}".format(v, k) for k, v in unsupported.items()) or "empty"))

    ctx["sketches"].add(sk.get("name"))
    ctx.setdefault("curve_ids", {})[sk.get("name")] = ids
    ctx.setdefault("frames", {})[sk.get("name")] = (
        spec if isinstance(spec, dict) else PLANE_FRAMES.get(spec))
    ctx.setdefault("planes", {})[sk.get("name")] = spec
    if sk.get("texts"):
        ctx.setdefault("texts", {})[sk.get("name")] = sk["texts"]

    extra = {}
    if ctx.get("constraints"):
        extra = emit_sketch_relations(sk, ids, out)
    return dict({"curves_made": made}, **extra) if not unsupported else \
        dict({"curves_made": made, "curves_skipped": unsupported}, **extra)



# Fusion constraint name -> SolidCraft command, for the ones that take two operands the same way.
CONSTRAINT_CMDS = {
    "parallel": "sketch.constraint.parallel",
    "perpendicular": "sketch.constraint.perpendicular",
    "collinear": "sketch.constraint.collinear",
    "concentric": "sketch.constraint.concentric",
    "equal": "sketch.constraint.equal",
    "tangent": "sketch.constraint.tangent",
    "symmetry": "sketch.constraint.symmetry",
    "midpoint": "sketch.constraint.midpoint",
}

# Dimension class name -> the kind of dimension to place, and how many operands that kind takes.
# A dimension recorded with more operands than its kind accepts measures something else; cutting
# the list to fit dimensions the wrong pair and still "applies".
DIMENSION_KINDS = {
    "linear": "distance", "offset": "distance", "lineardiameter": "diameter",
    "radial": "radius", "diameter": "diameter", "angular": "angle",
    "distancebetweenlines": "distance", "distancebetweenpointandline": "distance",
}
MAX_OPERANDS = {"distance": 2, "diameter": 1, "radius": 1, "angle": 2,
                "horizontal": 2, "vertical": 2}
# Constraints on a single line.
SINGLE_CONSTRAINT_CMDS = {
    "horizontal": "sketch.constraint.horizontal",
    "vertical": "sketch.constraint.vertical",
}
# A linear dimension's orientation: along X, along Y, or point to point.
ORIENTED = {"horizontal": "horizontal", "vertical": "vertical", "aligned": "distance"}


def emit_sketch_relations(sk, ids, out):
    """Re-apply Fusion's constraints and dimensions to the curves just created.

    Without these the geometry lands in the right place but holds no relationships, so changing a
    parameter moves nothing in the sketch. With them, a dimension driven by "width" still drives
    the part. Coincidence is left to the curve commands, which already join points that meet;
    re-stating it would only risk an over-constrained sketch for no gain.

    Every constraint or dimension not applied is counted under its reason, so a shortfall can be
    attributed rather than read as a silent pass.
    """
    made = {"constraints": 0, "dimensions": 0, "skipped": {}}

    def skip(reason):
        made["skipped"][reason] = made["skipped"].get(reason, 0) + 1

    for k in sk.get("constraints") or []:
        kind = (k.get("type") or "").lower()
        cmd = CONSTRAINT_CMDS.get(kind)
        refs = [ids.get(t) for t in (k.get("refs") or [])]
        refs = [r for r in refs if r]
        if kind in SINGLE_CONSTRAINT_CMDS:
            line = [r for r in refs if r.startswith("l") and "." not in r]
            if len(line) != 1:
                skip("constraint {}: operand not a translated line".format(kind))
                continue
            out.append({"command": SINGLE_CONSTRAINT_CMDS[kind], "params": {"line": line[0]}})
            made["constraints"] += 1
            continue
        if not cmd:
            skip("constraint {}: no mapping".format(kind or "?"))
            continue
        if len(refs) < 2:
            skip("constraint {}: operand not a translated curve".format(kind))
            continue
        out.append({"command": cmd, "params": {"a": refs[0], "b": refs[1]}})
        made["constraints"] += 1

    for d in sk.get("dimensions") or []:
        dtype = (d.get("type") or "").lower()
        kind = DIMENSION_KINDS.get(dtype)
        recorded = d.get("refs") or []
        refs = [ids.get(t) for t in recorded]
        value = d.get("expression")
        if d.get("is_driving") is False:
            # A driven (reference) dimension is measured from geometry other constraints fix.
            # Applied as a driving one it over-constrains the sketch, and the whole sketch is
            # refused. It carries no intent the rebuild needs, so it is left out, and counted.
            skip("{}: driven (reference) dimension in Fusion, not applied".format(dtype))
            continue
        if not value:
            skip("{}: no expression recorded".format(dtype or "?"))
            continue
        if not kind:
            skip("{}: no mapping".format(dtype or "?"))
            continue
        if not recorded or any(r is None for r in refs):
            skip("{}: operand is not a translated curve or curve point".format(dtype))
            continue
        orient = d.get("orientation")
        if kind == "distance" and orient:
            if orient not in ORIENTED:
                skip("{}: orientation {} has no mapping".format(dtype, orient))
                continue
            kind = ORIENTED[orient]
        if len(refs) > MAX_OPERANDS.get(kind, 2):
            skip("{}: {} operands, a {} dimension takes at most {}".format(
                dtype, len(refs), kind, MAX_OPERANDS.get(kind, 2)))
            continue
        params = {"entities": refs, "type": kind, "value": value}
        out.append({"command": "sketch.dimension", "params": params})
        made["dimensions"] += 1

    if not made["skipped"]:
        del made["skipped"]
    return {"relations": made} if (made["constraints"] or made["dimensions"]
                                   or made.get("skipped")) else {}


# ---------------------------------------------------------------------------
# features
# ---------------------------------------------------------------------------

def assume(ctx, text):
    """Record something the translation took on trust rather than from the record.

    A workaround that does not announce itself is how the largest errors in a reconstruction
    stay hidden: a dropped taper, a pick held by position, a convention assumed. Every one is
    listed on its step and again in the report's summary, every run."""
    ctx.setdefault("assumed", []).append(text)


def profiles_param(step, ctx):
    """Re-find each profile by a point inside it, which survives parameter changes.

    If the profile's own sketch was not translated, the feature cannot be built either: emitting
    it anyway produces a script that fails halfway, which is worse than one that stops short and
    says why.

    Never guess a selection. "all" is sent only when the feature itself says nothing was picked.
    A non-zero `profile_count` with no picks means the selection was lost in extraction, and
    taking every region of the sketch instead builds a confident wrong answer that every later
    step inherits.
    """
    profs = step.get("profiles")
    count = step.get("profile_count")
    if not profs:
        if count:
            raise Skip("profile_count {} but no profile recorded: an extraction gap; "
                       "re-extract rather than guess the selection".format(count))
        return "all"
    if step.get("profiles_incomplete") or (count and len(profs) < count):
        raise Skip("{} of {} profiles recorded: the rest of the selection was not "
                   "captured".format(step.get("profiles_recorded", len(profs)), count))
    wanted = {p.get("sketch") for p in profs if p.get("sketch")}
    missing = {w for w in wanted if w and w not in ctx["sketches"]}
    if missing:
        raise Skip("needs sketch {}, which was not translated".format(
            ", ".join(sorted(missing))))
    picks = []
    for p in profs:
        pick = loop_pick(p, ctx)
        if pick is None:
            q = profile_point(p)
            pick = {"point": q} if q else None
        if pick:
            picks.append(pick)
    if len(picks) != len(profs):
        raise Skip("{} of {} profiles carry a point".format(len(picks), len(profs)))
    return picks


def loop_pick(p, ctx):
    """The profile named by the curves of its outer loop, when every one of them was drawn.

    A centroid is a bearing, not a pick: in a ring it lies in the hole and picks the disc inside,
    and in a C shape it lies outside the region altogether. SolidCraft's {curves: [...]} finds the
    profile whose outer loop is made of exactly those curves, with the islands inside as its
    holes, and keeps finding it when parameters change."""
    loops = p.get("loops") or []
    outer = [lp for lp in loops if lp.get("outer")]
    if len(outer) != 1:
        return None
    ids = (ctx.get("curve_ids") or {}).get(p.get("sketch")) or {}
    cids = [ids.get(t) for t in outer[0].get("curves") or []]
    if not cids or any(c is None or "." in c for c in cids):
        return None
    return {"curves": sorted(set(cids), key=cids.index)}


def profile_point(p):
    """The pick for one recorded profile, in sketch coordinates.

    Fusion's Profile.areaProperties().centroid is already in sketch space. Extractors up to
    SCHEMA 17 recorded it under the name `centroid_model` and sent it through modelToSketchSpace
    once more for `point`, which is harmless on an XY sketch and wrong on any other (on YZ every
    `point` reads (-v, 0)). So: an explicit `centroid_sketch` first, then `centroid_model`'s first
    two coordinates, and `point` only when neither was recorded."""
    if p.get("centroid_sketch"):
        return list(p["centroid_sketch"][:2])
    c = p.get("centroid_model")
    if c and len(c) >= 2 and c[0] is not None and c[1] is not None:
        return [c[0], c[1]]
    return p.get("point")


def _unmapped(step, kind):
    return [u for u in (step.get("profiles_unmapped") or []) if u.get("type") == kind]


def _text_of(u):
    t = u.get("text") or (u.get("probe") or {}).get("text")
    return str(t).replace("str=", "") if t is not None else None


def emit_text_sketch(step, out, ctx):
    """An extrude of engraved or embossed text: draw the text in a sketch of its own.

    The new sketch sits on the text's own sketch plane and holds nothing but the text, so its
    "all" profiles are exactly the letters and no other feature's picks are disturbed."""
    picks = _unmapped(step, "SketchText")
    words = [w for w in (_text_of(u) for u in picks) if w]
    names = {u.get("sketch") for u in picks if u.get("sketch")}
    if len(names) != 1:
        raise Skip("extrudes {} sketch text profile(s) {}, and the record does not say which "
                   "sketch holds the text".format(len(picks), words or ""))
    name = names.pop()
    texts = (ctx.get("texts") or {}).get(name)
    if not texts or name not in ctx["sketches"]:
        raise Skip("extrudes sketch text {} on {}, whose text was not captured (needs "
                   "SCHEMA 17)".format(words or "", name))
    if words:
        texts = [t for t in texts if t.get("text") in words]
    if not texts:
        raise Skip("text {} not found in sketch {}".format(words, name))
    out.append({"command": "sketch.create", "params": {"plane": ctx["planes"][name]}})
    for t in texts:
        pos = t.get("position") or [0.0, 0.0]
        prm = {"text": t.get("text", ""), "at": [pos[0], pos[1]]}
        if t.get("height_mm"):
            prm["height"] = t["height_mm"]
        if t.get("angle_rad"):
            prm["angle"] = round(t["angle_rad"] * 180.0 / 3.141592653589793, 9)
        if t.get("font"):
            prm["font"] = t["font"]
        for k in ("bold", "italic"):
            if t.get(k):
                prm[k] = True
        out.append({"command": "sketch.text", "params": prm})
    assume(ctx, "text placed with Fusion's position as the baseline start and its height as "
                "the capital height; neither convention has been measured")
    return "all"


def emit_extrude(step, out, ctx):
    d = expr(step.get("distance"))
    to = step.get("to_point")
    if not d and not to:
        raise Skip("no distance expression and no target ({})".format(
            step.get("extent_definition") or "unknown extent"))

    if d:
        params = {"distance": d}
    else:
        # "To object": the extrude runs until it meets something. Saying where that something is
        # keeps the intent -- it still lands on the face rather than near where the face was.
        params = {"to": to}
        off = expr(step.get("to_offset"))
        if off and not str(off).startswith("0"):
            params["to_offset"] = off

    # Where it starts. An offset start keeps the volume exactly and moves the solid, so no volume
    # check can see it being dropped.
    start = step.get("start_definition") or ""
    if "Offset" in start:
        so = expr(step.get("start_offset"))
        if so is None:
            raise Skip("offset start with no offset recorded")
        if not str(so).startswith("0"):
            params["start_offset"] = so
    elif "FromEntity" in start:
        # From Object: the extrude starts on a face or a plane, not on its sketch.
        if step.get("start_plane"):
            params["from"] = {"plane": step["start_plane"]}
        elif step.get("start_point"):
            params["from"] = step["start_point"]
        else:
            raise Skip("starts from an object the record does not locate (no start_plane or "
                       "start_point)")
        so = expr(step.get("start_offset"))
        if so and not str(so).startswith("0"):
            params["start_offset"] = so
    elif start and "Profile" not in start:
        raise Skip("start {} is not translated yet".format(start))

    # What it extrudes: sketch regions, a model face, or sketch text.
    faces = step.get("profile_faces")
    if step.get("profiles") and (faces or _unmapped(step, "BRepFace")):
        # One extrude takes regions or faces, not both; sending the regions alone would drop
        # the faces without a word.
        raise Skip("extrudes sketch regions and model faces together, which one SolidCraft "
                   "extrude cannot take")
    if not step.get("profiles") and faces and _unmapped(step, "BRepFace"):
        pts = [f["point"] for f in faces if f.get("point")]
        if len(pts) != len(faces) or (step.get("profile_count") and
                                      len(pts) != step["profile_count"]):
            raise Skip("{} face profile(s) recorded for profile_count {}".format(
                len(pts), step.get("profile_count")))
        curved = [f.get("surface") for f in faces if f.get("surface") not in (None, "Plane")]
        if curved:
            raise Skip("extrudes a face that is not flat ({})".format(", ".join(curved)))
        params["faces"] = pts
    elif not step.get("profiles") and _unmapped(step, "SketchText"):
        params["profiles"] = emit_text_sketch(step, out, ctx)
    else:
        params["profiles"] = profiles_param(step, ctx)
    params["operation"] = op_of(step)

    t = expr(step.get("taper"))
    if t and not str(t).startswith("0"):
        params["taper"] = t
    symmetric = (str(step.get("extent_type")) == "2"
                 or step.get("is_symmetric") in (True, "True")
                 or "Symmetric" in (step.get("extent_definition") or ""))
    if symmetric:
        params["direction"] = "symmetric"
        # Fusion's symmetric distance is per side unless isFullLength is set; SolidCraft reads a
        # symmetric distance as the total. Sent unchanged, the solid is built half as thick.
        full = step.get("symmetric_full_length")
        if full in (True, "True"):
            pass
        else:
            params["convention"] = "legacy_per_side"
            if full is None:
                assume(ctx, "symmetric distance read per side (Fusion's default); "
                            "isFullLength was not recorded")
    d2 = expr(step.get("distance_two"))
    if d2:
        params["distance2"] = d2
    name_bodies(step, params, ctx)
    out.append({"command": "solid.extrude", "params": params})
    return {}


def name_bodies(step, params, ctx):
    """Name a new solid as Fusion names it, and send a cut or join only to its participants.

    A cut or join in a design with several bodies may act on only some of them. SolidCraft takes
    them as `targets`, by name, so the bodies must carry the names Fusion gave them. A solid is
    named only when the feature makes exactly one, and targets are sent only when every
    participant is a solid the rebuild has named; otherwise the feature reaches every solid in
    its path, and says so."""
    known = ctx.setdefault("bodies", set())
    made = step.get("result_bodies") or []
    if params.get("operation") == "new" and len(made) == 1 and made[0]:
        params["body_name"] = made[0]
        known.add(made[0])
    elif params.get("operation") == "new" and len(made) > 1:
        assume(ctx, "{} bodies made, left with SolidCraft's names".format(len(made)))
    parts = step.get("participant_bodies") or []
    if parts and params.get("operation") in ("join", "cut", "intersect"):
        if all(n in known for n in parts):
            params["targets"] = list(parts)
        else:
            assume(ctx, "participants {} are not all bodies the rebuild named; the feature "
                        "acts on every solid it reaches".format(parts))


def _sets_of(step, size_keys):
    """One record per edge set. A single Fusion fillet can round groups to different radii, so
    each set becomes its own command rather than being flattened to one size."""
    sets = step.get("edge_sets")
    if sets:
        return [(s["edge_points"], next((expr(s.get(k)) for k in size_keys if s.get(k)), None),
                 s.get("tangent_chain"))
                for s in sets if s.get("edge_points")]
    pts = step.get("edge_points")
    if pts:
        return [(pts, next((expr(step.get(k)) for k in size_keys if step.get(k)), None),
                 step.get("tangent_chain"))]
    return []


def _chain(params, chain, ctx):
    """Fusion extends each picked edge along its tangent chain unless the set turns it off;
    SolidCraft's default is on. Sent explicitly whenever it was recorded."""
    if isinstance(chain, bool):
        params["tangent_chain"] = chain
    elif chain in ("True", "False"):
        params["tangent_chain"] = chain == "True"
    else:
        assume(ctx, "tangent chain taken as on (Fusion's default); isTangentChain was not "
                    "recorded")
    return params


def _largest_first(step, ctx, size_keys):
    """Fusion blends all of a feature's edge sets at once; SolidCraft takes one size per call.
    Applied one after another they must go largest first: a small round applied before a large
    one beside it is refused where the two meet, or leaves a different solid."""
    sets = step.get("edge_sets") or []

    def size(s):
        for k in size_keys:
            v = s.get(k)
            if isinstance(v, dict) and v.get("value_mm") is not None:
                return v["value_mm"]
        return None
    sizes = [size(s) for s in sets if s.get("edge_points")]
    if len(sizes) > 1:
        if all(v is not None for v in sizes):
            if sizes != sorted(sizes, reverse=True):
                assume(ctx, "edge sets applied largest first, not in recorded order")
            return sorted([s for s in sets if s.get("edge_points")],
                          key=lambda s: -size(s))
        assume(ctx, "edge sets applied in recorded order: not every set records its size")
    return None


def emit_fillet(step, out, ctx):
    ordered = _largest_first(step, ctx, ("radius",))
    sets = _sets_of(dict(step, edge_sets=ordered) if ordered else step, ("radius",))
    if not sets:
        raise Skip("no edge geometry captured ({} edges referenced)".format(
            step.get("edge_count", "?")))
    made = 0
    for pts, size, chain in sets:
        size = size or expr(step.get("radius"))
        if not size:
            continue
        out.append({"command": "solid.fillet",
                    "params": _chain({"edges": pts, "radius": size}, chain, ctx)})
        made += 1
    if not made:
        raise Skip("no radius expression on any edge set")
    return {"edge_sets": made, "edges": sum(len(s[0]) for s in sets)}


def emit_chamfer(step, out, ctx):
    ordered = _largest_first(step, ctx, ("distance", "radius"))
    sets = _sets_of(dict(step, edge_sets=ordered) if ordered else step,
                    ("distance", "radius"))
    if not sets:
        raise Skip("no edge geometry captured ({} edges referenced)".format(
            step.get("edge_count", "?")))
    made = 0
    for pts, size, chain in sets:
        size = size or expr(step.get("distance")) or expr(step.get("radius"))
        if not size:
            continue
        out.append({"command": "solid.chamfer",
                    "params": _chain({"edges": pts, "distance": size}, chain, ctx)})
        made += 1
    if not made:
        raise Skip("no chamfer distance on any edge set")
    return {"edge_sets": made, "edges": sum(len(s[0]) for s in sets)}


def emit_shell(step, out, ctx):
    pts = step.get("face_points") or []
    t = expr(step.get("thickness"))
    if not t:
        raise Skip("no thickness expression")
    out.append({"command": "solid.shell", "params": {"faces": pts, "thickness": t,
                                                     "direction": "inside"}})
    return {"faces": len(pts)}


def emit_draft(step, out, ctx):
    pts = step.get("face_points")
    if not pts:
        raise Skip("no face geometry captured")
    a = expr(step.get("angle"))
    if not a:
        raise Skip("no draft angle expression")
    # The neutral plane is where the drafted wall keeps its size and orients the whole feature.
    # It used to be sent as XY for every draft, which hinges the wall in the wrong place and
    # builds a different solid with no error.
    o, n = step.get("neutral_point"), step.get("neutral_normal")
    if not o or not n:
        raise Skip("no neutral plane recorded (re-extract with the draft rolled back)")
    params = {"faces": pts, "angle": a, "neutral": {"origin": o, "normal": n}}
    if step.get("flipped") in (True, "True"):
        params["pull"] = [-c for c in n]
    out.append({"command": "solid.draft", "params": params})
    return {"faces": len(pts)}


def world_axis(axis):
    """Name the world axis a revolve turns about, or None if it is not one of them.

    Only X, Y and Z through the origin can be named. A parallel axis offset from the origin is
    a different axis entirely, so it has to be refused rather than rounded to the nearest name --
    the earlier version guessed "x" unconditionally, which silently produced the wrong solid.
    """
    if not axis or not axis.get("start") or not axis.get("end"):
        return None
    s, e = axis["start"], axis["end"]
    d = [e[i] - s[i] for i in range(3)]
    length = sum(c * c for c in d) ** 0.5
    if length < 1e-9:
        return None
    d = [c / length for c in d]
    for i, name in enumerate("XYZ"):
        if abs(abs(d[i]) - 1.0) > 1e-6:
            continue
        # Aligned with this axis; it must also pass through the origin to *be* that axis.
        off = [s[j] for j in range(3) if j != i]
        if max(abs(v) for v in off) <= 1e-6:
            return name
        return None
    return None


def axis_lies_in(frame, name):
    """Is world axis `name` contained in this sketch plane?

    A revolve turns a profile about an axis in its own plane; naming an axis that merely exists
    in the world gets the right-sounding answer and the wrong solid, which the engine then
    rejects with "the Y axis does not lie in the sketch plane".
    """
    if not frame:
        return True  # unknown plane: let the engine judge it rather than refuse wrongly
    i = "XYZ".index(name)
    d = [1.0 if j == i else 0.0 for j in range(3)]
    x, y, o = frame["x_dir"], frame["y_dir"], frame["origin"]
    # Plane normal, then: the direction must be perpendicular to it and the origin must be on it.
    n = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]
    if abs(sum(n[k] * d[k] for k in range(3))) > 1e-6:
        return False
    return abs(sum(n[k] * o[k] for k in range(3))) <= 1e-6


def emit_revolve(step, out, ctx):
    name = world_axis(step.get("axis"))
    if not name:
        raise Skip("axis is not a world axis through the origin ({})".format(
            "no axis captured" if not step.get("axis") else "offset or oblique"))
    for prof in step.get("profiles") or []:
        frame = (ctx.get("frames") or {}).get(prof.get("sketch"))
        if not axis_lies_in(frame, name):
            raise Skip("the {} axis does not lie in sketch {}'s plane".format(
                name, prof.get("sketch")))
    params = {"axis": name, "angle": expr(step.get("angle"), "360 deg"),
              "profiles": profiles_param(step, ctx), "operation": op_of(step)}
    a2 = expr(step.get("angle2"))
    if a2:
        params["angle2"] = a2
    if str(step.get("extent_type")) == "2" or step.get("is_symmetric") in (True, "True"):
        params["direction"] = "symmetric"
    out.append({"command": "solid.revolve", "params": params})
    return {"axis": name}


def emit_offset_faces(step, out, ctx):
    pts = step.get("face_points")
    if not pts:
        raise Skip("no face geometry captured ({} faces referenced)".format(
            step.get("face_count", "?")))
    d = expr(step.get("distance"))
    if not d:
        raise Skip("no offset distance expression")
    out.append({"command": "solid.offset_face", "params": {"faces": pts, "distance": d}})
    return {"faces": len(pts)}


def fusion_matrix_to_solidcraft(m):
    """Fusion Matrix3D.asArray() -> a SolidCraft occurrence transform.

    Fusion's array is row-major with the translation in the last COLUMN, in centimeters.
    SolidCraft's transform carries the translation in the last ROW, in millimeters. They are
    transposes, and a converter has to do both halves: transposing alone leaves the part a tenth
    of the way to where it belongs; scaling alone turns it."""
    if not m or len(m) != 16:
        raise ValueError("a 4x4 matrix has 16 entries, got {}".format(len(m or [])))
    rows = [[float(m[r * 4 + c]) for c in range(4)] for r in range(4)]
    out = [[rows[c][r] for c in range(4)] for r in range(4)]
    for c in range(3):
        out[3][c] = round(out[3][c] * 10.0, 9)
    return out


def emit_occurrence(step, out, ctx):
    t = step.get("transform")
    placement = fusion_matrix_to_solidcraft(t) if t else None
    identity = placement == [[1.0 if r == c else 0.0 for c in range(4)] for r in range(4)]
    raise Skip("an occurrence places another design{}; assemblies are not translated yet"
               .format("" if identity or not placement else " at a non-identity transform"),
               {"placement_mm": placement} if placement else {})


HANDLERS = {
    "Sketch": emit_sketch,
    "ExtrudeFeature": emit_extrude,
    "FilletFeature": emit_fillet,
    "ChamferFeature": emit_chamfer,
    "ShellFeature": emit_shell,
    "DraftFeature": emit_draft,
    "RevolveFeature": emit_revolve,
    "OffsetFacesFeature": emit_offset_faces,
    "Occurrence": emit_occurrence,
}


def translate(doc, with_constraints=False):
    """Timeline document -> (command script, coverage report)."""
    cmds = []
    steps = []
    ctx = {"sketches": set(), "constraints": with_constraints}
    assumptions = []

    # Fusion's auto-named model parameters ("d4") are driven by features, not set by hand, so
    # they cannot be re-created as inputs. Where a user parameter leans on one, substitute its
    # measured value: the number survives even though the link to the feature does not.
    model = {m["name"]: m for m in doc.get("model_parameters", []) if m.get("name")}
    user_names = {p["name"] for p in doc.get("parameters", [])}
    substituted = {}

    def resolve(expression):
        if not expression:
            return expression, []
        used = []

        def sub(m):
            tok = m.group(0)
            if tok in user_names or tok in UNITS or tok not in model:
                return tok
            val = model[tok].get("value")
            if val is None:
                return tok
            used.append(tok)
            # Fusion reports lengths in centimeters; parameters here are written in mm.
            unit = (model[tok].get("unit") or "").strip()
            return "({} {})".format(round(val * (10.0 if unit in CM_UNITS else 1.0), 9),
                                    "mm" if unit in CM_UNITS else unit).rstrip() \
                if unit else "({})".format(round(val, 9))

        return re.sub(r"\b[A-Za-z_]\w*\b", sub, expression), used

    for p in order_parameters(doc.get("parameters", [])):
        expression, used = resolve(p["expression"])
        prm = {"name": p["name"], "expression": expression}
        if p.get("unit"):
            prm["unit"] = p["unit"]
        if p.get("comment"):
            prm["comment"] = p["comment"]
        if used:
            substituted[p["name"]] = used
        cmds.append({"command": "parameters.add", "params": prm})

    for step in doc.get("timeline", []):
        kind = step.get("entity") or "unknown"
        rec = {"index": step.get("index"), "name": step.get("name"), "entity": kind}

        if step.get("suppressed"):
            rec.update(status="skipped", reason="suppressed in Fusion")
            steps.append(rec)
            continue

        handler = HANDLERS.get(kind)
        if handler is None:
            rec.update(status="untranslated", reason="no mapping for {} yet".format(kind))
            steps.append(rec)
            continue

        mark = len(cmds)
        ctx["assumed"] = []
        try:
            detail = handler(step, cmds, ctx) or {}
            rec.update(status="translated", commands=len(cmds) - mark,
                       command_end=len(cmds), **detail)
            if ctx["assumed"]:
                rec["assumptions"] = list(ctx["assumed"])
                for a in ctx["assumed"]:
                    assumptions.append({"index": rec["index"], "name": rec["name"],
                                        "assumption": a})
        except Skip as e:
            del cmds[mark:]  # never leave half a feature behind
            rec.update(status="untranslated", reason=str(e), **e.detail)
        except Exception as e:
            del cmds[mark:]
            rec.update(status="error", reason="{}: {}".format(type(e).__name__, e))
        steps.append(rec)

    done = sum(1 for s in steps if s["status"] == "translated")
    report = {
        "design": doc.get("name"),
        "path": doc.get("path"),
        "units": doc.get("units"),
        "parameters": len(doc.get("parameters", [])),
        "steps_total": len(steps),
        "steps_translated": done,
        "coverage": round(done / len(steps), 4) if steps else 0.0,
        "commands": len(cmds),
        "substituted_model_params": substituted,
        "assumptions": assumptions,
        "steps": steps,
    }
    return {"commands": cmds}, report


# A build that has not answered by this deadline is CUT OFF: that is a fact about the deadline,
# not about the design. It is never a pass, never a build failure and never evidence of a kernel
# loop. Set it from a measured build of a comparable design, with margin (3x is a sound start).
DEFAULT_TIMEOUT_S = 300


def _eval(cli, script_path, timeout):
    script_path = os.path.abspath(script_path)
    try:
        p = subprocess.run([cli, "eval", script_path], capture_output=True, text=True,
                           timeout=timeout, cwd=os.path.dirname(cli) or None)
    except subprocess.TimeoutExpired:
        return None, {"ok": False, "cut_off": True, "timeout_s": timeout,
                      "error": "cut off after {} s with no answer (a deadline, not a result)"
                               .format(timeout)}
    txt = (p.stdout or "").strip()
    if p.returncode != 0 or not txt.startswith("{"):
        # The whole message, always. A refusal lists every route the kernel tried and why each
        # declined, and the clause naming the cause is at the END: cutting it to a column width
        # is how a campaign spent days on diagnoses built without the one sentence that mattered.
        err = (p.stderr or "").strip() or (p.stdout or "").strip() or "no output"
        return None, {"ok": False, "exit_code": p.returncode, "error": err}
    try:
        d, _ = json.JSONDecoder().raw_decode(txt)   # the CLI may append a plain-text note
    except ValueError as e:
        return None, {"ok": False, "exit_code": p.returncode,
                      "error": "unreadable output ({}): {}".format(e, txt)}
    return d, None


def verify(cli, script_path, timeout=DEFAULT_TIMEOUT_S):
    """Build the translated script and report what SolidCraft actually made of it."""
    d, err = _eval(cli, script_path, timeout)
    if err:
        return err
    t = d.get("total") or {}
    # Getting measurements back at all means every command ran: a failing step makes the CLI
    # exit non-zero with the error instead. Zero bodies is a legitimate result -- plenty of real
    # designs are sketch-only references with no solid in them -- so it is reported, not treated
    # as failure.
    return {"ok": True, "bodies": d.get("body_count") or 0,
            "solids": bool(d.get("body_count")),
            "volume_mm3": t.get("volume_mm3"), "area_mm2": t.get("area_mm2"),
            "faces": t.get("faces"), "bbox": _bbox_of(d)}


def _bbox_of(d):
    lo = hi = None
    for b in d.get("bodies") or []:
        bb = b.get("bbox") or {}
        if not bb.get("min") or not bb.get("max"):
            continue
        lo = list(bb["min"]) if lo is None else [min(x, y) for x, y in zip(lo, bb["min"])]
        hi = list(bb["max"]) if hi is None else [max(x, y) for x, y in zip(hi, bb["max"])]
    return [lo, hi] if lo is not None else None


def per_step_states(cli, script_path, report, timeout=DEFAULT_TIMEOUT_S):
    """Build the script once per translated step, cut at that step's last command, and measure.

    This is the rebuild's half of the per-step comparison (stepcheck.py has the other): it says
    WHICH step diverged, instead of leaving a wrong final volume with every step a suspect."""
    with open(script_path, encoding="utf-8") as fh:
        script = json.load(fh)
    out = []
    prefix = os.path.splitext(os.path.abspath(script_path))[0] + ".prefix.json"
    try:
        for s in report.get("steps", []):
            if s.get("status") != "translated" or not s.get("command_end"):
                continue
            with open(prefix, "w", encoding="utf-8") as fh:
                json.dump({"commands": script["commands"][:s["command_end"]]}, fh)
            d, err = _eval(cli, prefix, timeout)
            rec = {"index": s["index"], "name": s.get("name")}
            if err:
                rec.update(err)
            else:
                t = d.get("total") or {}
                rec.update(volume_mm3=t.get("volume_mm3") or 0.0, faces=t.get("faces"),
                           bodies=d.get("body_count") or 0, bbox=_bbox_of(d))
            out.append(rec)
            if err:
                break   # every later prefix contains the same failure
    finally:
        if os.path.exists(prefix):
            os.remove(prefix)
    return out


def fusion_volumes(export_dir):
    """Fusion's own volume per design, from the export manifest.

    Building without error only proves a script ran; it says nothing about whether the result is
    the part you started with. A rebuilt timeline and the STEP export of the same design should
    agree on how much material there is, and that is the only check here that can actually catch
    a translation that is quietly wrong -- a missed cut, a fillet on the wrong edge, an extrude
    that went the other way.
    """
    manifest = os.path.join(export_dir, "manifest.json")
    if not os.path.exists(manifest):
        return {}
    out = {}
    try:
        with open(manifest, encoding="utf-8") as fh:
            for r in json.load(fh).get("designs", []):
                m = r.get("measure") or {}
                if m.get("volume_mm3") and r.get("step"):
                    stem = os.path.splitext(r["step"].replace("\\", "/"))[0]
                    out[stem.lower()] = m["volume_mm3"]
    except Exception:
        return {}
    return out


# Volume on curved faces is measured from a tessellation; a plain cylinder reads 1.1e-4 under
# analytic, so this sits above that floor and far below anything a real mistranslation costs.
REBUILD_TOL = 1e-3


def compare_to_fusion(report, rel_stem, volumes):
    """Judge a rebuilt design against Fusion's measurement of the original."""
    want = volumes.get(rel_stem.lower())
    v = report.get("verify") or {}
    if want is None or not v.get("ok") or not v.get("volume_mm3"):
        return
    got = v["volume_mm3"]
    drift = abs(got - want) / want if want else None
    report["fusion_volume_mm3"] = want
    report["volume_drift"] = drift
    if drift is not None and drift <= REBUILD_TOL:
        # Only a design whose every step translated can be called a faithful rebuild; a partial
        # one matching by luck is still partial.
        report["fidelity"] = ("exact" if report["coverage"] >= 1.0 else "partial-but-matching")
    else:
        report["fidelity"] = "volume-mismatch"


def one(path, out_path, cli, do_verify, with_constraints=False, timeout=DEFAULT_TIMEOUT_S,
        per_step=False):
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    script, report = translate(doc, with_constraints)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(script, fh, indent=2)
    with open(os.path.splitext(out_path)[0] + ".coverage.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    if do_verify:
        report["verify"] = verify(cli, out_path, timeout)
        if per_step:
            import stepcheck
            ref = stepcheck.reference_states(doc)
            if ref:
                ours = per_step_states(cli, out_path, report, timeout)
                rows, first = stepcheck.compare(ref, ours)
                report["per_step"] = {"rows": rows, "first_divergence": first}
                report["per_step_table"] = stepcheck.table(rows, first)
            else:
                report["per_step"] = {"error": "the timeline carries no per-step state "
                                               "(re-extract with MEASURE_EACH_STEP on)"}
        with open(os.path.splitext(out_path)[0] + ".coverage.json", "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", help=".timeline.json file, or a folder with --all")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--all", action="store_true", help="translate every timeline under a folder")
    ap.add_argument("--outdir", default=os.path.join(ROOT, "rebuilt"))
    ap.add_argument("--verify", action="store_true", help="build each script and measure it")
    ap.add_argument("--cli", default=DEFAULT_CLI)
    ap.add_argument("--constraints", action="store_true",
                    help="also re-apply sketch constraints and dimensions "
                         "(parametric sketches, but an over-constrained one fails "
                         "the whole script)")
    ap.add_argument("--against", default=os.path.join(ROOT, "export"),
                    help="export tree whose manifest holds Fusion's own volumes")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S,
                    help="seconds one build may take before it is reported CUT OFF (default "
                         "%(default)s). Set it from a measured build plus margin; a cut-off is "
                         "never a pass and never evidence of a hang")
    ap.add_argument("--per-step", action="store_true",
                    help="with --verify: also build the script cut at every translated step "
                         "and compare each step with Fusion's per-step state (stepcheck.py)")
    args = ap.parse_args()

    if args.verify and not os.path.exists(args.cli):
        sys.exit("solidcraft-cli not found at {}".format(args.cli))

    if args.all:
        root = os.path.abspath(os.path.expanduser(args.input))
        files = []
        for dp, _d, names in os.walk(root):
            for n in names:
                if n.endswith(".timeline.json"):
                    files.append(os.path.join(dp, n))
        if not files:
            sys.exit(
                "no .timeline.json files under {}\n\n"
                "{}\n"
                "Run the ExtractTimeline script inside Fusion first:\n"
                "  Utilities > ADD-INS > Scripts and Add-Ins > ExtractTimeline > Run\n"
                "It writes one .timeline.json per design to ~/fusion-to-solidcraft/timeline.".format(
                    root,
                    "That folder does not exist yet." if not os.path.isdir(root)
                    else "That folder exists but is empty.",
                )
            )
        files.sort()

        volumes = fusion_volumes(args.against) if args.verify else {}
        if args.verify:
            print("{} designs have a Fusion volume to check against\n".format(len(volumes))
                  if volumes else
                  "no export manifest at {} -- builds will be checked for success only,\n"
                  "not for correctness. Run ExportAllDesigns in Fusion to enable that.\n"
                  .format(args.against))

        reports = []
        for f in files:
            rel = os.path.relpath(f, root).replace("\\", "/")
            stem = rel[: -len(".timeline.json")]
            out_path = os.path.join(args.outdir, stem + ".json")
            try:
                r = one(f, out_path, args.cli, args.verify, args.constraints, args.timeout,
                        args.per_step)
                # The document's own "path" is its folder, so two designs in one folder share it.
                # Carry the full stem as well, which is what identifies a design everywhere else
                # (the export manifest, the rebuilt scripts, this report).
                r["stem"] = stem
            except Exception as e:
                print("FAIL {} - {}".format(rel, e))
                continue
            if args.verify and volumes:
                compare_to_fusion(r, stem, volumes)
            reports.append(r)
            v = r.get("verify") or {}
            vs = ""
            if args.verify:
                if v.get("cut_off"):
                    vs = " | CUT OFF after {:g} s".format(v["timeout_s"])
                elif not v.get("ok"):
                    vs = " | BUILD FAILED"
                elif r.get("fidelity") == "exact":
                    vs = " | MATCHES FUSION"
                elif r.get("fidelity") == "partial-but-matching":
                    vs = " | volume matches (partial)"
                elif r.get("fidelity") == "volume-mismatch":
                    vs = " | VOLUME OFF {:.2%}".format(r.get("volume_drift") or 0)
                else:
                    vs = " | built {} bodies".format(v.get("bodies"))
                fd = (r.get("per_step") or {}).get("first_divergence")
                if fd is not None:
                    vs += " | first divergence at step {}".format(fd)
            print("{:>5.0%}  {:>3}/{:<3} steps  {}{}{}".format(
                r["coverage"], r["steps_translated"], r["steps_total"], stem, vs,
                " | {} assumption(s)".format(len(r["assumptions"])) if r["assumptions"]
                else ""))

        os.makedirs(args.outdir, exist_ok=True)
        with open(os.path.join(args.outdir, "rebuild-report.json"), "w", encoding="utf-8") as fh:
            json.dump({"designs": reports}, fh, indent=2)

        tot = sum(r["steps_total"] for r in reports)
        got = sum(r["steps_translated"] for r in reports)
        print("\n{} designs, {}/{} timeline steps translated ({:.0%})".format(
            len(reports), got, tot, (got / tot) if tot else 0))

        cut = [r for r in reports if (r.get("verify") or {}).get("cut_off")]
        if cut:
            print("\n{} build(s) CUT OFF at {:g} s -- not results; re-run them with a deadline "
                  "set from a measured build".format(len(cut), args.timeout))
        assumed = sum(len(r["assumptions"]) for r in reports)
        if assumed:
            print("\n{} assumption(s) taken on trust across {} design(s); each is listed in "
                  "its coverage file".format(assumed, sum(1 for r in reports if r["assumptions"])))

        checked = [r for r in reports if r.get("fidelity")]
        if checked:
            exact = sum(1 for r in checked if r["fidelity"] == "exact")
            part = sum(1 for r in checked if r["fidelity"] == "partial-but-matching")
            off = sum(1 for r in checked if r["fidelity"] == "volume-mismatch")
            print("\nchecked against Fusion's own volumes: {} faithful, {} matching but "
                  "partial, {} wrong".format(exact, part, off))

        missing = {}
        for r in reports:
            for s in r["steps"]:
                if s["status"] != "translated":
                    missing[s["entity"]] = missing.get(s["entity"], 0) + 1
        if missing:
            print("\nmost common untranslated steps:")
            for k, v in sorted(missing.items(), key=lambda kv: -kv[1])[:12]:
                print("  {:<34} {}".format(k, v))
        print("\nreport: {}".format(os.path.join(args.outdir, "rebuild-report.json")))
        return 0

    out_path = args.out or os.path.splitext(os.path.splitext(args.input)[0])[0] + ".json"
    r = one(args.input, out_path, args.cli, args.verify, args.constraints, args.timeout,
            args.per_step)
    print("{}: {}/{} steps translated ({:.0%}), {} commands".format(
        r["design"], r["steps_translated"], r["steps_total"], r["coverage"], r["commands"]))
    for s in r["steps"]:
        if s["status"] != "translated":
            print("  {} #{} {} - {}".format(s["status"], s["index"], s["entity"],
                                            s.get("reason", "")))
    for a in r["assumptions"]:
        print("  ASSUMED #{} {} - {}".format(a["index"], a["name"], a["assumption"]))
    if args.verify:
        print("verify:", json.dumps(r.get("verify")))
        if r.get("per_step_table"):
            print(r["per_step_table"])
        elif (r.get("per_step") or {}).get("error"):
            print("per-step:", r["per_step"]["error"])
    print("script: {}".format(out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
