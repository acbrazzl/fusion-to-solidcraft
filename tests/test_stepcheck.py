# SPDX-License-Identifier: Apache-2.0
"""Tests for stepcheck: judging a rebuild step by step against Fusion's per-step measurements.

Invented numbers throughout. The first test is the reason the module exists: two errors of equal
size and opposite sign cancel in the running total, so a cumulative check passes both steps."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stepcheck  # noqa: E402


BOX = ((0.0, 0.0, 0.0), (27.613, 15.287, 8.461))     # an invented block's extent
LIFT = 3.627                                          # the same block, raised


def st(i, v, faces=6, bodies=1, bbox=BOX):
    return {"index": i, "volume_mm3": v, "faces": faces, "bodies": bodies,
            "bbox": [list(bbox[0]), list(bbox[1])]}


class PerStepShare(unittest.TestCase):

    def test_cancelling_errors_are_both_caught(self):
        ref = [st(1, 600), st(2, 575), st(3, 550)]
        ours = [st(1, 600), st(2, 579), st(3, 550)]   # +4 at step 2, -4 at step 3
        rows, first = stepcheck.compare(ref, ours)
        self.assertEqual(rows[-1]["cumulative_error_mm3"], 0.0)   # the total looks perfect
        self.assertEqual([r["index"] for r in rows if r["flags"]], [2, 3])
        self.assertEqual(first, 2)
        self.assertAlmostEqual(rows[1]["share"], 4.0 / 25.0)

    def test_exact_volume_with_extra_faces_is_a_divergence(self):
        ref = [st(1, 1000.0, faces=6)]
        ours = [st(1, 1000.0, faces=11)]
        rows, first = stepcheck.compare(ref, ours)
        self.assertIn("faces", rows[0]["flags"])
        self.assertEqual(first, 1)

    def test_exact_volume_in_the_wrong_place_is_a_divergence(self):
        lifted = ((0.0, 0.0, LIFT), (BOX[1][0], BOX[1][1], BOX[1][2] + LIFT))
        ref = [st(1, 1000.0, bbox=lifted)]
        ours = [st(1, 1000.0, bbox=BOX)]
        rows, first = stepcheck.compare(ref, ours)
        self.assertIn("bbox", rows[0]["flags"])

    def test_a_reference_no_op_must_stay_a_no_op(self):
        ref = [st(1, 1000.0), st(2, 1000.0)]
        ours_same = [st(1, 1000.0), st(2, 1000.0)]
        ours_moved = [st(1, 1000.0), st(2, 1000.5)]
        self.assertIsNone(stepcheck.compare(ref, ours_same)[1])
        self.assertEqual(stepcheck.compare(ref, ours_moved)[1], 2)

    def test_identical_runs_have_no_divergence(self):
        """The control: the instrument must be able to say 'nothing wrong'."""
        ref = [st(1, 1000.0), st(2, 900.0, faces=10), st(3, 850.0, faces=14)]
        rows, first = stepcheck.compare(ref, [dict(r) for r in ref])
        self.assertIsNone(first)
        self.assertFalse(any(r["flags"] for r in rows))

    def test_a_missing_step_is_a_divergence_not_a_skip(self):
        ref = [st(1, 1000.0), st(2, 900.0)]
        ours = [st(1, 1000.0)]
        rows, first = stepcheck.compare(ref, ours)
        self.assertEqual(first, 2)
        self.assertIn("missing", rows[1]["flags"])

    def test_tessellation_noise_on_a_large_step_is_not_flagged(self):
        ref = [st(1, 20000.0)]
        ours = [st(1, 20000.0 * (1 - 1.1e-4))]   # a cylinder's tessellation floor
        self.assertIsNone(stepcheck.compare(ref, ours)[1])


class ReferenceStates(unittest.TestCase):

    def test_reads_extractor_state_records(self):
        doc = {"timeline": [
            {"index": 0, "entity": "Sketch", "state": {"solid_bodies": 0, "volume_mm3": 0.0}},
            {"index": 1, "entity": "ExtrudeFeature",
             "state": {"solid_bodies": 1, "volume_mm3": 600.0,
                       "bbox_mm": [list(BOX[0]), list(BOX[1])]}}]}
        ref = stepcheck.reference_states(doc)
        self.assertEqual(ref[1]["volume_mm3"], 600.0)
        self.assertEqual(ref[1]["bodies"], 1)
        self.assertEqual(ref[1]["bbox"], [list(BOX[0]), list(BOX[1])])
        self.assertIsNone(ref[1]["faces"])   # not recorded by the extractor: not compared


if __name__ == "__main__":
    unittest.main()
