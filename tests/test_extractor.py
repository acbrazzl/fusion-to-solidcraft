# SPDX-License-Identifier: Apache-2.0
"""The extractor's readers, run against stand-in Fusion API objects.

ExtractTimeline.py runs inside Fusion, where `adsk` exists; here a stub module takes its place
and small objects answer the few properties each reader asks for. This proves what each reader
RECORDS from a given API answer. It cannot prove what Fusion answers: that is checked on a real
extraction run (see docs/RUNBOOK.md, "Verifying a change")."""

import importlib.util
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "fusion", "ExtractTimeline", "ExtractTimeline.py")


def load_extractor():
    adsk = types.ModuleType("adsk")
    adsk.core = types.ModuleType("adsk.core")
    adsk.fusion = types.ModuleType("adsk.fusion")
    adsk.doEvents = lambda: None
    sys.modules.update({"adsk": adsk, "adsk.core": adsk.core, "adsk.fusion": adsk.fusion})
    spec = importlib.util.spec_from_file_location("ExtractTimeline", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Coll:
    def __init__(self, items):
        self._items = list(items)
        self.count = len(self._items)

    def item(self, i):
        return self._items[i]

    def __iter__(self):
        return iter(self._items)


class P:
    def __init__(self, x, y, z=0.0):
        self.x, self.y, self.z = x, y, z


class Param:
    def __init__(self, expression, value_cm, name):
        self.expression, self.value, self.name = expression, value_cm, name


class SketchLinearDimension:
    def __init__(self, driving, expression, value_cm, orientation=None):
        self.isDriving = driving
        self.parameter = Param(expression, value_cm, "d1")
        if orientation is not None:
            self.orientation = orientation


class Tok:
    """Any entity that has a token."""
    def __init__(self, token):
        self.entityToken = token


class SketchText:
    text = "AB1"
    fontName = "Plain Sans"
    isBold = False
    height = 0.3236    # cm
    angle = 0.0
    position = P(0.3851, 0.1239)


class StubBody:
    def __init__(self, name, faces=6):
        self.name = name
        self.isSolid = True
        self.isVisible = True
        self.isLightBulbOn = True
        self.faces = Coll([None] * faces)

        class Props:
            volume = 1.0
            area = 6.0
        self.physicalProperties = Props()

        class BB:
            minPoint = P(0, 0, 0)
            maxPoint = P(1, 1, 1)
        self.boundingBox = BB()


class Sketch:
    def __init__(self, dims=(), texts=()):
        self.sketchDimensions = Coll(dims)
        self.sketchTexts = Coll(texts)


class Extractor(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.x = load_extractor()

    def test_schema_is_bumped(self):
        """Resumable runs skip files already at SCHEMA: a new capture must bump it."""
        self.assertGreaterEqual(self.x.SCHEMA, 18)

    def test_dimensions_record_driving_and_driven(self):
        sk = Sketch(dims=[SketchLinearDimension(True, "27.613 mm", 2.7613),
                          SketchLinearDimension(False, "15.287 mm", 1.5287)])
        dims = self.x.sketch_dimensions(sk)
        self.assertEqual([d.get("is_driving") for d in dims], [True, False])

    def test_linear_dimensions_record_their_orientation(self):
        sk = Sketch(dims=[SketchLinearDimension(True, "27.613 mm", 2.7613, orientation=1),
                          SketchLinearDimension(True, "15.287 mm", 1.5287, orientation=2),
                          SketchLinearDimension(True, "15.287 mm", 1.5287, orientation=0)])
        self.assertEqual([d.get("orientation") for d in self.x.sketch_dimensions(sk)],
                         ["horizontal", "vertical", "aligned"])

    def test_profile_loops_are_curve_tokens_outer_first(self):
        class Loop:
            def __init__(self, outer, toks):
                self.isOuter = outer
                self.profileCurves = Coll([type("PC", (), {"sketchEntity": Tok(t)})()
                                           for t in toks])

        class Profile:
            profileLoops = Coll([Loop(False, ["bore"]), Loop(True, ["rim"])])
        self.assertEqual(self.x.profile_loops(Profile()),
                         [{"outer": True, "curves": ["rim"]},
                          {"outer": False, "curves": ["bore"]}])

    def test_an_unreadable_loop_curve_records_no_loops(self):
        class Loop:
            isOuter = True
            profileCurves = Coll([type("PC", (), {"sketchEntity": None})()])

        class Profile:
            profileLoops = Coll([Loop()])
        self.assertIsNone(self.x.profile_loops(Profile()))

    def test_edge_sets_record_the_tangent_chain(self):
        class Edge:
            def pointOnEdge(self):
                return P(2.7613, 0.0, 0.8461)

        class EdgeSet:
            edges = Coll([Edge()])
            isTangentChain = False

        class Fillet:
            edgeSets = Coll([EdgeSet()])
        sets = self.x.edge_sets(Fillet())
        self.assertIs(sets[0].get("tangent_chain"), False)

    def test_features_record_their_result_bodies(self):
        class ExtrudeFeature:
            name = "Pad"
            bodies = Coll([StubBody("Slab")])
            isSuppressed = False
        rec = self.x.describe_feature(ExtrudeFeature(), None)
        self.assertEqual(rec.get("result_bodies"), ["Slab"])

    def test_a_start_plane_is_recorded_by_name(self):
        class ConstructionPlane:
            name = "Datum"

        class FromEntityStartDefinition:
            entity = ConstructionPlane()

        class ExtrudeFeature:
            name = "Pad"
            startExtent = FromEntityStartDefinition()
            isSuppressed = False
        rec = self.x.describe_feature(ExtrudeFeature(), None)
        self.assertEqual(rec.get("start_definition"), "FromEntityStartDefinition")
        self.assertEqual(rec.get("start_plane"), "Datum")

    def test_sketch_text_is_captured_in_millimeters(self):
        texts = self.x.sketch_texts(Sketch(texts=[SketchText()]))
        self.assertEqual(len(texts), 1)
        t = texts[0]
        self.assertEqual(t["text"], "AB1")
        self.assertAlmostEqual(t["height_mm"], 3.236, places=9)
        self.assertEqual([round(c, 9) for c in t["position"][:2]], [3.851, 1.239])

    def test_each_step_state_counts_faces(self):
        class Root:
            bRepBodies = Coll([StubBody("A", faces=6), StubBody("B", faces=10)])
            allOccurrences = []

        class Design:
            rootComponent = Root()
        m = self.x.measure(Design())
        self.assertEqual(m["faces"], 16)
        self.assertEqual(m["solid_bodies"], 2)

    def test_participants_and_symmetric_full_length(self):
        class Sym:
            isFullLength = True
        Sym.__name__ = "SymmetricExtentDefinition"

        class ExtrudeFeature:
            name = "Pad"
            participantBodies = [StubBody("A"), StubBody("B")]
            extentOne = Sym()
            isSuppressed = False
        rec = self.x.describe_feature(ExtrudeFeature(), 1)
        self.assertEqual(rec.get("participant_bodies"), ["A", "B"])
        self.assertIs(rec.get("symmetric_full_length"), True)

    def test_profile_point_is_not_transformed_twice(self):
        """areaProperties() is already in sketch space; a second modelToSketchSpace moved
        every point off the XY plane."""
        class YZSketch:
            name = "Base"

            def modelToSketchSpace(self, q):       # what a YZ sketch does to a model point
                return P(-q.y, 0.0, q.x)

        class Area:
            centroid = P(2.7613, 0.1529)           # sketch (u, v), cm
            area = 0.3779

        class Profile:
            parentSketch = YZSketch()

            def areaProperties(self):
                return Area()
        picks, unmapped = self.x.profile_picks(Coll([Profile()]))
        self.assertEqual(unmapped, [])
        self.assertEqual([round(c, 9) for c in picks[0]["point"]], [27.613, 1.529])
        self.assertEqual([round(c, 9) for c in picks[0]["centroid_sketch"]], [27.613, 1.529])


if __name__ == "__main__":
    unittest.main()
