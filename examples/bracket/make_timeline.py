#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Write bracket.timeline.json: an invented L-bracket, recorded the way ExtractTimeline writes a
real design.

The shape is plain on purpose: an L-shaped profile extruded symmetrically, a window cut through
the base, and a round in the inside corner. Everything is sketched on XY. Every dimension is invented. A real record's per-step
`state` comes from Fusion; here it comes from the closed forms below, so the example can be
checked without Fusion.

    python examples/bracket/make_timeline.py      rewrites bracket.timeline.json and
                                                  bracket-mistake.timeline.json

bracket-mistake.timeline.json is the same record with one wrong flag: it says the symmetric
extrude's distance is the full length, not per side. The rebuild is then half as wide, and the
per-step check points at the step that went wrong.
"""

import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))

BASE = 38.417     # base length, along X
THK = 4.217       # base thickness, along Y
TALL = 21.539     # wall height, along Y
WALL = 3.871      # wall thickness, along X
HALF = 9.283      # half the width, along Z: Fusion's symmetric distance is per side
WIN_X = 19.268    # window start, along X
WIN_W = 8.613     # window length, along X
WIN_HALF = 4.451  # half the window's width, along Z
OVER = 1.137      # how far the window's sketch runs past the base on each side
ROUND = 2.371     # inside-corner round


def mm(v, name=None):
    rec = {"expression": "%g mm" % v if name is None else name, "value_mm": v}
    return rec


def line(a, b, tok):
    return {"type": "line", "construction": False, "start": a, "end": b, "token": tok}


def l_profile():
    """The L on the XY plane, as (x, y) pairs, counterclockwise from the origin."""
    return [[0.0, 0.0], [BASE, 0.0], [BASE, THK], [WALL, THK], [WALL, TALL], [0.0, TALL]]


def polygon_area_centroid(pts):
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        k = x0 * y1 - x1 * y0
        a += k
        cx += (x0 + x1) * k
        cy += (y0 + y1) * k
    a *= 0.5
    return a, [cx / (6 * a), cy / (6 * a)]


def state(volume, faces):
    return {"solid_bodies": 1, "volume_mm3": round(volume, 6), "faces": faces,
            "bbox_mm": [[0.0, 0.0, -HALF], [BASE, TALL, HALF]]}


def build():
    pts = l_profile()
    area, centroid = polygon_area_centroid(pts)
    width = 2 * HALF
    v1 = area * width
    v2 = v1 - WIN_W * THK * 2 * WIN_HALF
    # A concave round adds the corner's spandrel, (1 - pi/4) r^2, along the whole width.
    v3 = v2 + (1 - math.pi / 4) * ROUND ** 2 * width

    profile = {"name": "Profile", "plane": {"name": "XY", "kind": "ConstructionPlane"},
               "curves": [line(pts[i], pts[(i + 1) % 6], "edge%d" % i) for i in range(6)],
               "constraints": [], "dimensions": [], "profile_count": 1}
    w = [[WIN_X, -OVER], [WIN_X + WIN_W, -OVER], [WIN_X + WIN_W, THK + OVER],
         [WIN_X, THK + OVER]]
    window = {"name": "Window", "plane": {"name": "XY", "kind": "ConstructionPlane"},
              "curves": [line(w[i], w[(i + 1) % 4], "side%d" % i) for i in range(4)],
              "constraints": [], "dimensions": [], "profile_count": 1}
    wmid = [WIN_X + WIN_W / 2, THK / 2]
    timeline = [
        {"index": 0, "name": "Profile", "entity": "Sketch", "suppressed": False,
         "sketch": profile, "state": {"solid_bodies": 0, "volume_mm3": 0.0, "faces": 0}},
        {"index": 1, "name": "Bracket", "entity": "ExtrudeFeature", "suppressed": False,
         "operation": "3", "extent_type": "2",
         "extent_definition": "SymmetricExtentDefinition", "symmetric_full_length": False,
         "distance": mm(HALF), "profile_count": 1, "result_bodies": ["Bracket"],
         "profiles": [{"sketch": "Profile", "point": centroid, "centroid_sketch": centroid,
                       "area_mm2": round(area, 6),
                       "loops": [{"outer": True, "curves": ["edge%d" % i for i in range(6)]}]}],
         "state": state(v1, 8)},
        {"index": 2, "name": "Window", "entity": "Sketch", "suppressed": False,
         "sketch": window, "state": state(v1, 8)},
        {"index": 3, "name": "Cutout", "entity": "ExtrudeFeature", "suppressed": False,
         "operation": "1", "extent_type": "2",
         "extent_definition": "SymmetricExtentDefinition", "symmetric_full_length": False,
         "distance": mm(WIN_HALF), "profile_count": 1, "participant_bodies": ["Bracket"],
         "profiles": [{"sketch": "Window", "point": wmid, "centroid_sketch": wmid,
                       "area_mm2": round(WIN_W * (THK + 2 * OVER), 6),
                       "loops": [{"outer": True, "curves": ["side%d" % i for i in range(4)]}]}],
         "state": state(v2, 12)},
        {"index": 4, "name": "Corner", "entity": "FilletFeature", "suppressed": False,
         "edge_sets": [{"edge_points": [[WALL, THK, 0.0]], "radius": mm(ROUND),
                        "tangent_chain": False, "kind": "ConstantRadiusFilletEdgeSet"}],
         "state": state(v3, 13)},
    ]
    return {"schema": 18, "name": "Bracket", "id": "example-bracket", "version": 1,
            "path": "Examples/Bracket", "units": "mm", "parameters": [],
            "timeline": timeline, "components": [], "stats": {}}


def mistake():
    doc = build()
    doc["name"] = "BracketMistake"
    doc["timeline"][1]["symmetric_full_length"] = True
    return doc


if __name__ == "__main__":
    for fname, doc in (("bracket.timeline.json", build()),
                       ("bracket-mistake.timeline.json", mistake())):
        out = os.path.join(HERE, fname)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
            fh.write("\n")
        print("wrote", out)
