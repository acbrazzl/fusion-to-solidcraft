# SPDX-License-Identifier: Apache-2.0
"""Unit tests for timeline_to_solidcraft.translate().

These need neither Fusion nor solidcraft-cli. Each test is one convention or one guard that a
real reconstruction got wrong at least once: the record looks plausible, the translated script
builds, and the solid is wrong. Every timeline here is invented plain geometry, with
deliberately irregular dimensions named below.

    python -m unittest discover -s tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import timeline_to_solidcraft as t2s  # noqa: E402

W, H, T = 27.613, 15.287, 8.461     # a plain block
PER_SIDE, FULL = 3.193, 6.386       # a symmetric extrude, read per side and as a total
OFF = 3.627                         # an offset start
CUT = 1.247                         # a shallow cut
ANGLE = 3.719                       # a draft angle, degrees
R_SMALL, R_LARGE = 1.427, 3.271     # two blend sizes
TEXT_AT, TEXT_H = [3.851, 1.239], 3.236


def mm(v):
    return {"expression": "%g mm" % v, "value_mm": v}


def rect_sketch(w=W, h=H, name="Base", tokens=False):
    c = [[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]]
    curves = [{"type": "line", "construction": False, "start": c[i], "end": c[(i + 1) % 4]}
              for i in range(4)]
    if tokens:
        for i, cv in enumerate(curves):
            cv["token"] = "tok%d" % i
    return {"name": name, "plane": {"name": "XY", "kind": "ConstructionPlane"},
            "curves": curves, "constraints": [], "dimensions": [], "profile_count": 1}


def doc_of(*steps, params=None):
    return {"name": "T", "path": "Test/T", "units": "mm", "parameters": params or [],
            "timeline": list(steps)}


def sketch_step(sk, index=0):
    return {"index": index, "name": sk["name"], "entity": "Sketch", "suppressed": False,
            "sketch": sk}


def extrude_step(index=1, **kw):
    st = {"index": index, "name": "Pad%d" % index, "entity": "ExtrudeFeature",
          "suppressed": False, "operation": "3", "distance": mm(T), "profile_count": 1,
          "profiles": [{"sketch": "Base", "point": [W / 2, H / 2], "area_mm2": W * H}]}
    st.update(kw)
    return st


def commands(script, name):
    return [c for c in script["commands"] if c["command"] == name]


def step_rec(report, index):
    return next(s for s in report["steps"] if s["index"] == index)


class SymmetricExtent(unittest.TestCase):
    """Fusion's symmetric distance is per side unless isFullLength says otherwise; SolidCraft's
    `direction: symmetric` reads its distance as the total. Sent unchanged, the rebuilt solid is
    half as thick, it builds, and nothing reports it."""

    def test_per_side_is_sent_with_the_per_side_convention(self):
        st = extrude_step(extent_type="2", extent_definition="SymmetricExtentDefinition",
                          distance=mm(PER_SIDE))
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        ext = commands(script, "solid.extrude")[0]["params"]
        self.assertEqual(ext.get("direction"), "symmetric")
        self.assertEqual(ext.get("convention"), "legacy_per_side")
        self.assertEqual(ext["distance"], mm(PER_SIDE)["expression"])
        # isFullLength was not recorded, so the per-side reading is an assumption and must say so.
        self.assertTrue(step_rec(report, 1).get("assumptions"))

    def test_full_length_is_sent_as_a_total(self):
        st = extrude_step(extent_type="2", symmetric_full_length=True, distance=mm(FULL))
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        ext = commands(script, "solid.extrude")[0]["params"]
        self.assertEqual(ext.get("direction"), "symmetric")
        self.assertNotIn("convention", ext)
        self.assertFalse(step_rec(report, 1).get("assumptions"))


class StartOffset(unittest.TestCase):
    """An offset start keeps the volume and moves the solid: no volume check can see it."""

    def test_offset_start_is_sent(self):
        st = extrude_step(start_definition="OffsetStartDefinition", start_offset=mm(OFF))
        script, _ = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude")[0]["params"].get("start_offset"),
                         mm(OFF)["expression"])

    def test_from_object_start_is_not_silently_dropped(self):
        st = extrude_step(start_definition="FromEntityStartDefinition")
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude"), [])
        self.assertEqual(step_rec(report, 1)["status"], "untranslated")


class ProfileSelection(unittest.TestCase):
    """Never guess a selection. A feature whose own profile count is non-zero but whose picks were
    not recorded has lost its selection in extraction; taking every region of the sketch built a
    confident wrong answer that every later step inherited."""

    def test_count_without_picks_is_an_extraction_gap_not_all(self):
        st = extrude_step(profile_count=2)
        del st["profiles"]
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude"), [])
        rec = step_rec(report, 1)
        self.assertEqual(rec["status"], "untranslated")
        self.assertIn("extraction gap", rec["reason"])

    def test_partial_picks_are_refused(self):
        st = extrude_step(profile_count=2, profiles_incomplete=True, profiles_recorded=1)
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude"), [])
        self.assertIn("1 of 2", step_rec(report, 1)["reason"])

    def test_face_profiles_extrude_the_face(self):
        top = [W / 2, H / 2, T]
        st = extrude_step(profile_count=1, operation="0",
                          profile_faces=[{"point": top, "area_mm2": W * H,
                                          "normal": [0.0, 0.0, 1.0]}],
                          profiles_unmapped=[{"type": "BRepFace"}])
        del st["profiles"]
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        ext = commands(script, "solid.extrude")[0]["params"]
        self.assertEqual(ext.get("faces"), [top])
        self.assertNotIn("profiles", ext)
        self.assertEqual(step_rec(report, 1)["status"], "translated")

    def test_regions_and_faces_in_one_extrude_are_refused(self):
        """One extrude cannot take both; sending the regions alone drops the faces silently."""
        st = extrude_step(profile_count=2, operation="0",
                          profile_faces=[{"point": [W / 2, H / 2, T], "surface": "Plane",
                                          "normal": [0.0, 0.0, 1.0]}],
                          profiles_unmapped=[{"type": "BRepFace"}])
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude"), [])
        self.assertIn("faces", step_rec(report, 1)["reason"])

    def test_a_curved_face_is_refused(self):
        st = extrude_step(profile_count=1, operation="0",
                          profile_faces=[{"point": [W, H / 2, T / 2], "surface": "Cylinder"}],
                          profiles_unmapped=[{"type": "BRepFace"}])
        del st["profiles"]
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude"), [])
        self.assertIn("not flat", step_rec(report, 1)["reason"])

    def test_text_profiles_are_named_in_the_reason(self):
        st = extrude_step(profile_count=1,
                          profiles_unmapped=[{"type": "SketchText",
                                              "probe": {"text": "str=AB1"}}])
        del st["profiles"]
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude"), [])
        self.assertIn("text", step_rec(report, 1)["reason"].lower())

    def test_text_profiles_build_from_captured_text(self):
        sk = rect_sketch()
        sk["texts"] = [{"text": "AB1", "height_mm": TEXT_H, "angle_rad": 0.0,
                        "position": TEXT_AT + [0.0]}]
        st = extrude_step(profile_count=1, operation="1", distance=mm(CUT),
                          profiles_unmapped=[{"type": "SketchText", "sketch": "Base",
                                              "text": "AB1"}])
        del st["profiles"]
        script, report = t2s.translate(doc_of(sketch_step(sk), st))
        txt = commands(script, "sketch.text")
        self.assertEqual(len(txt), 1)
        self.assertEqual(txt[0]["params"]["text"], "AB1")
        self.assertEqual(txt[0]["params"]["at"], TEXT_AT)
        # The text goes in a sketch of its own on the same plane, so "all" is exactly the
        # letters and the profile picks of every other feature are untouched.
        self.assertEqual(len(commands(script, "sketch.create")), 2)
        self.assertEqual(commands(script, "solid.extrude")[0]["params"]["profiles"], "all")
        self.assertEqual(step_rec(report, 1)["status"], "translated")


class ProfileFrame(unittest.TestCase):
    """On a sketch whose transform is not the identity, extractors up to SCHEMA 16 wrote the
    profile centroid in SKETCH coordinates under the name `centroid_model`, and `point` as that
    centroid sent through modelToSketchSpace a second time. On a YZ sketch every `point` then
    reads (-v, 0) and picks nothing, or the wrong region."""

    def test_pick_uses_the_sketch_frame_centroid(self):
        sk = rect_sketch()
        sk["plane"] = {"name": "YZ", "kind": "ConstructionPlane"}
        u, v = W / 2, H / 2
        st = extrude_step(profiles=[{"sketch": "Base", "point": [-v, 0.0],
                                     "centroid_model": [u, v, 0.0], "area_mm2": W * H}])
        script, _ = t2s.translate(doc_of(sketch_step(sk), st))
        self.assertEqual(commands(script, "solid.extrude")[0]["params"]["profiles"],
                         [{"point": [u, v]}])

    def test_explicit_sketch_centroid_wins(self):
        st = extrude_step(profiles=[{"sketch": "Base", "point": [OFF, OFF],
                                     "centroid_sketch": [W / 2, H / 2],
                                     "centroid_model": [W, H, 0.0]}])
        script, _ = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude")[0]["params"]["profiles"],
                         [{"point": [W / 2, H / 2]}])


class Draft(unittest.TestCase):
    """The neutral plane orients the whole draft. The translator used to send XY for every
    draft; a hinge in the wrong place builds a tilted wall that is the wrong solid."""

    def base(self):
        return [sketch_step(rect_sketch()), extrude_step()]

    def draft(self, **kw):
        d = {"index": 2, "name": "Taper", "entity": "DraftFeature", "suppressed": False,
             "angle": {"expression": "%g deg" % ANGLE}, "face_points": [[W, H / 2, T / 2]]}
        d.update(kw)
        return d

    def test_recorded_neutral_plane_is_used(self):
        top = [W / 2, H / 2, T]
        script, _ = t2s.translate(doc_of(*self.base(), self.draft(
            neutral_point=top, neutral_normal=[0.0, 0.0, 1.0])))
        p = commands(script, "solid.draft")[0]["params"]
        self.assertEqual(p["neutral"], {"origin": top, "normal": [0.0, 0.0, 1.0]})

    def test_missing_neutral_plane_is_refused_not_assumed(self):
        script, report = t2s.translate(doc_of(*self.base(), self.draft()))
        self.assertEqual(commands(script, "solid.draft"), [])
        self.assertIn("neutral", step_rec(report, 2)["reason"])


class SketchDimensions(unittest.TestCase):

    def run_dims(self, dims):
        sk = rect_sketch(tokens=True)
        sk["dimensions"] = dims
        script, report = t2s.translate(doc_of(sketch_step(sk)), with_constraints=True)
        return commands(script, "sketch.dimension"), step_rec(report, 0)

    def test_driven_dimension_is_not_applied_as_driving(self):
        """A driven (reference) dimension in Fusion is measured from other geometry. Applied as
        a driving one it over-constrains the sketch and the whole sketch is refused."""
        dims, rec = self.run_dims([
            dict(mm(W), type="linear", refs=["tok0"], is_driving=True),
            dict(mm(H), type="linear", refs=["tok1"], is_driving=False)])
        self.assertEqual(len(dims), 1)
        self.assertEqual(dims[0]["params"]["value"], mm(W)["expression"])
        self.assertIn("driven", " ".join(rec["relations"]["skipped"]))

    def test_unexpressible_two_entity_dimension_is_skipped_with_a_reason(self):
        """Three operands must not be cut to two: that dimensions something else."""
        dims, rec = self.run_dims([dict(mm(CUT), type="offset",
                                        refs=["tok0", "tok1", "tok2"])])
        self.assertEqual(dims, [])
        self.assertTrue(rec["relations"]["skipped"])

    def test_every_skip_has_a_reason(self):
        dims, rec = self.run_dims([
            {"type": "linear", "expression": "", "refs": ["tok0"]},
            dict(mm(CUT), type="linear", refs=["not-a-token"])])
        self.assertEqual(dims, [])
        skipped = rec["relations"]["skipped"]
        self.assertIsInstance(skipped, dict)
        self.assertEqual(sum(skipped.values()), 2)


class FilletOrder(unittest.TestCase):
    """Fusion blends every edge set of one feature at once; SolidCraft takes one size per call.
    Sequential calls must go largest first or the small round is refused where the large one
    meets it."""

    def test_sets_go_largest_first_and_say_so(self):
        f = {"index": 2, "name": "Round", "entity": "FilletFeature", "suppressed": False,
             "edge_sets": [{"edge_points": [[0.0, 0.0, T / 2]], "radius": mm(R_SMALL)},
                           {"edge_points": [[W, 0.0, T / 2]], "radius": mm(R_LARGE)}]}
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), extrude_step(), f))
        sizes = [c["params"]["radius"] for c in commands(script, "solid.fillet")]
        self.assertEqual(sizes, [mm(R_LARGE)["expression"], mm(R_SMALL)["expression"]])
        self.assertTrue(step_rec(report, 2).get("assumptions"))


class Occurrence(unittest.TestCase):
    """Fusion's Matrix3D is row-major with the translation in the last COLUMN, in cm. SolidCraft's
    occurrence transform carries the translation in the last ROW, in mm. They are transposes."""

    def test_matrix_conversion(self):
        tx, ty, tz = W / 10, -H / 10, T / 10          # Fusion's translation, in cm
        fusion = [0.0, -1.0, 0.0, tx,
                  1.0, 0.0, 0.0, ty,
                  0.0, 0.0, 1.0, tz,
                  0.0, 0.0, 0.0, 1.0]
        m = t2s.fusion_matrix_to_solidcraft(fusion)
        for got, want in zip(m[3][:3], [W, -H, T]):
            self.assertAlmostEqual(got, want, places=9)
        self.assertEqual([m[0][3], m[1][3], m[2][3]], [0.0, 0.0, 0.0])
        # Rotation transposed: Fusion's row 0 (0, -1, 0) is SolidCraft's column 0.
        self.assertEqual([m[0][0], m[1][0], m[2][0]], [0.0, -1.0, 0.0])

    def test_non_identity_occurrence_is_reported_with_its_placement(self):
        occ = {"index": 3, "name": "Part:1", "entity": "Occurrence", "suppressed": False,
               "transform": [1, 0, 0, W / 10, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]}
        _, report = t2s.translate(doc_of(occ))
        rec = step_rec(report, 3)
        self.assertEqual(rec["status"], "untranslated")
        self.assertAlmostEqual(rec["placement_mm"][3][0], W, places=9)
        self.assertEqual(rec["placement_mm"][3][1:3], [0.0, 0.0])


def pointed_rect(w=W, h=H, name="Base"):
    """A rectangle whose curves and corner points carry tokens, as Fusion records them."""
    sk = rect_sketch(w, h, name=name, tokens=True)
    for i, cv in enumerate(sk["curves"]):
        cv["point_tokens"] = {"start": "p%d" % i, "end": "p%d" % ((i + 1) % 4)}
    return sk


class OrientedDimensions(unittest.TestCase):
    """A linear dimension is attached to sketch points, and measures along X, along Y or point
    to point. Point operands were dropped as untranslatable, and with them every size."""

    def run_sketch(self, sk):
        script, report = t2s.translate(doc_of(sketch_step(sk)), with_constraints=True)
        return script, step_rec(report, 0)

    def test_point_operands_map_to_curve_points(self):
        sk = pointed_rect()
        sk["dimensions"] = [dict(mm(W), type="linear", orientation="horizontal",
                                 refs=["p0", "p1"])]
        script, _ = self.run_sketch(sk)
        dim = commands(script, "sketch.dimension")[0]["params"]
        self.assertEqual(dim["entities"], ["l1.start", "l1.end"])
        self.assertEqual(dim["type"], "horizontal")

    def test_vertical_and_aligned_orientations(self):
        sk = pointed_rect()
        sk["dimensions"] = [dict(mm(H), type="linear", orientation="vertical", refs=["p1", "p2"]),
                            dict(mm(H), type="linear", orientation="aligned", refs=["p1", "p2"])]
        script, _ = self.run_sketch(sk)
        self.assertEqual([d["params"]["type"] for d in commands(script, "sketch.dimension")],
                         ["vertical", "distance"])

    def test_one_operand_constraints_are_applied(self):
        sk = pointed_rect()
        sk["constraints"] = [{"type": "horizontal", "refs": ["tok0"]},
                             {"type": "vertical", "refs": ["tok1"]}]
        script, _ = self.run_sketch(sk)
        self.assertEqual(commands(script, "sketch.constraint.horizontal")[0]["params"],
                         {"line": "l1"})
        self.assertEqual(commands(script, "sketch.constraint.vertical")[0]["params"],
                         {"line": "l2"})


class LoopPicks(unittest.TestCase):
    """A centroid is a bearing, not a pick: in a ring it lies in the hole and picks the disc
    inside. The outer loop's curves name the region exactly, holes included."""

    def ring(self):
        return {"name": "Base", "plane": {"name": "XY", "kind": "ConstructionPlane"},
                "curves": [{"type": "circle", "center": [0.0, 0.0], "radius_mm": W / 2,
                            "token": "outer"},
                           {"type": "circle", "center": [0.0, 0.0], "radius_mm": H / 2,
                            "token": "inner"}],
                "constraints": [], "dimensions": [], "profile_count": 2}

    def test_ring_is_picked_by_its_outer_loop(self):
        st = extrude_step(profiles=[{"sketch": "Base", "point": [0.0, 0.0],
                                     "loops": [{"outer": True, "curves": ["outer"]},
                                               {"outer": False, "curves": ["inner"]}]}])
        script, _ = t2s.translate(doc_of(sketch_step(self.ring()), st))
        self.assertEqual(commands(script, "solid.extrude")[0]["params"]["profiles"],
                         [{"curves": ["c1"]}])

    def test_unmapped_loop_falls_back_to_the_point(self):
        st = extrude_step(profiles=[{"sketch": "Base", "point": [0.0, 0.0],
                                     "loops": [{"outer": True, "curves": ["not-drawn"]}]}])
        script, _ = t2s.translate(doc_of(sketch_step(self.ring()), st))
        self.assertEqual(commands(script, "solid.extrude")[0]["params"]["profiles"],
                         [{"point": [0.0, 0.0]}])


class TangentChains(unittest.TestCase):
    """Fusion extends a picked edge along its tangent chain unless the set says not to, and
    SolidCraft's default is on. A set recorded with the chain off must be sent that way."""

    def fillet(self, **set_kw):
        es = dict({"edge_points": [[W / 2, 0.0, T]], "radius": mm(R_SMALL)}, **set_kw)
        return {"index": 2, "name": "Round", "entity": "FilletFeature", "suppressed": False,
                "edge_sets": [es]}

    def run_fillet(self, f):
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), extrude_step(), f))
        return commands(script, "solid.fillet")[0]["params"], step_rec(report, 2)

    def test_chain_off_is_sent(self):
        p, _ = self.run_fillet(self.fillet(tangent_chain=False))
        self.assertIs(p.get("tangent_chain"), False)

    def test_chain_on_is_sent(self):
        p, rec = self.run_fillet(self.fillet(tangent_chain=True))
        self.assertIs(p.get("tangent_chain"), True)
        self.assertFalse(rec.get("assumptions"))

    def test_unrecorded_chain_is_announced(self):
        _, rec = self.run_fillet(self.fillet())
        self.assertTrue(rec.get("assumptions"))

    def test_chamfer_too(self):
        c = {"index": 2, "name": "Bevel", "entity": "ChamferFeature", "suppressed": False,
             "edge_sets": [{"edge_points": [[W / 2, 0.0, T]], "distance": mm(R_SMALL),
                            "tangent_chain": False}]}
        script, _ = t2s.translate(doc_of(sketch_step(rect_sketch()), extrude_step(), c))
        self.assertIs(commands(script, "solid.chamfer")[0]["params"].get("tangent_chain"), False)


class FromObjectStart(unittest.TestCase):
    """An extrude may start on a face or a plane instead of its sketch. Dropped, the solid starts
    on the sketch plane: the right volume, in the wrong place."""

    def test_start_on_a_face(self):
        top = [W / 2, H / 2, T]
        st = extrude_step(index=2, operation="0", start_definition="FromEntityStartDefinition",
                          start_point=top)
        script, _ = t2s.translate(doc_of(sketch_step(rect_sketch()), extrude_step(), st))
        self.assertEqual(commands(script, "solid.extrude")[1]["params"].get("from"), top)

    def test_start_on_a_named_plane_with_an_offset(self):
        st = extrude_step(start_definition="FromEntityStartDefinition", start_plane="Datum",
                          start_offset=mm(OFF))
        script, _ = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        p = commands(script, "solid.extrude")[0]["params"]
        self.assertEqual(p.get("from"), {"plane": "Datum"})
        self.assertEqual(p.get("start_offset"), mm(OFF)["expression"])

    def test_start_object_not_recorded_is_refused(self):
        st = extrude_step(start_definition="FromEntityStartDefinition")
        script, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertEqual(commands(script, "solid.extrude"), [])
        self.assertIn("start", step_rec(report, 1)["reason"])


class Participants(unittest.TestCase):
    """A cut or join in a design with several bodies may act on only some of them. Without the
    names, a rebuild applies it to every solid it reaches."""

    def two_blocks(self):
        right = rect_sketch(name="Right")
        for cv in right["curves"]:
            cv["start"] = [cv["start"][0] + 2 * W, cv["start"][1]]
            cv["end"] = [cv["end"][0] + 2 * W, cv["end"][1]]
        return [sketch_step(rect_sketch(name="Left"), 0),
                extrude_step(1, result_bodies=["Slab"],
                             profiles=[{"sketch": "Left", "point": [W / 2, H / 2]}]),
                sketch_step(right, 2),
                extrude_step(3, result_bodies=["Tile"],
                             profiles=[{"sketch": "Right", "point": [2.5 * W, H / 2]}])]

    def test_new_bodies_are_named_and_targets_sent(self):
        cut = extrude_step(4, operation="1", participant_bodies=["Tile"],
                           profiles=[{"sketch": "Right", "point": [2.5 * W, H / 2]}])
        script, report = t2s.translate(doc_of(*self.two_blocks(), cut))
        ext = commands(script, "solid.extrude")
        self.assertEqual([e["params"].get("body_name") for e in ext[:2]], ["Slab", "Tile"])
        self.assertEqual(ext[2]["params"].get("targets"), ["Tile"])
        self.assertFalse(step_rec(report, 4).get("assumptions"))

    def test_unknown_participant_is_announced_not_sent(self):
        cut = extrude_step(4, operation="1", participant_bodies=["Elsewhere"],
                           profiles=[{"sketch": "Right", "point": [2.5 * W, H / 2]}])
        script, report = t2s.translate(doc_of(*self.two_blocks(), cut))
        self.assertNotIn("targets", commands(script, "solid.extrude")[2]["params"])
        self.assertTrue(step_rec(report, 4).get("assumptions"))


class Announcements(unittest.TestCase):

    def test_report_lists_every_assumption(self):
        st = extrude_step(extent_type="2")
        _, report = t2s.translate(doc_of(sketch_step(rect_sketch()), st))
        self.assertTrue(report["assumptions"])
        self.assertEqual(report["assumptions"][0]["index"], 1)


if __name__ == "__main__":
    unittest.main()
