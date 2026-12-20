# SPDX-License-Identifier: Apache-2.0
"""verify() against a stand-in CLI: full refusals, and a cut-off that is never a result.

The stand-in is a small Python script written to a temporary folder; it behaves like
`solidcraft-cli eval` in exactly the one way each test needs."""

import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import timeline_to_solidcraft as t2s  # noqa: E402

LONG_TAIL = "and the clause that names the cause is here at the very end"


def fake_cli(folder, source):
    path = os.path.join(folder, "fake-cli")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!" + sys.executable + "\n" + textwrap.dedent(source))
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


class Verify(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.script = os.path.join(self.tmp, "s.json")
        with open(self.script, "w", encoding="utf-8") as fh:
            json.dump({"commands": [{"command": "a"}, {"command": "b"}, {"command": "c"}]}, fh)

    @unittest.skipIf(os.name == "nt", "the stand-in CLI is a POSIX script")
    def test_a_refusal_is_kept_whole(self):
        """A kernel refusal lists every route it tried; the cause is in the last clause."""
        cli = fake_cli(self.tmp, """
            import sys
            sys.stderr.write("error: step 3 (solid.fillet): refused: " + "route declined; " * 60
                             + %r + "\\n")
            sys.exit(1)
            """ % LONG_TAIL)
        v = t2s.verify(cli, self.script)
        self.assertFalse(v["ok"])
        self.assertIn(LONG_TAIL, v["error"])

    @unittest.skipIf(os.name == "nt", "the stand-in CLI is a POSIX script")
    def test_a_timeout_is_a_cut_off_not_a_failure_or_a_pass(self):
        cli = fake_cli(self.tmp, """
            import time
            time.sleep(30)
            """)
        v = t2s.verify(cli, self.script, timeout=1)
        self.assertFalse(v["ok"])
        self.assertTrue(v.get("cut_off"))
        self.assertEqual(v.get("timeout_s"), 1)
        self.assertIn("cut off", v["error"])

    @unittest.skipIf(os.name == "nt", "the stand-in CLI is a POSIX script")
    def test_per_step_states_build_each_prefix(self):
        """One build per translated feature, cut at that feature's last command."""
        cli = fake_cli(self.tmp, """
            import json, sys
            n = len(json.load(open(sys.argv[2]))["commands"])
            print(json.dumps({"body_count": 1, "bodies": [{"bbox": {"min": [0, 0, 0],
                              "max": [n, 1, 1]}}],
                              "total": {"volume_mm3": 100.0 * n, "faces": n}}))
            """)
        report = {"steps": [
            {"index": 0, "status": "translated", "command_end": 1},
            {"index": 1, "status": "untranslated"},
            {"index": 2, "status": "translated", "command_end": 3}]}
        ours = t2s.per_step_states(cli, self.script, report)
        self.assertEqual([s["index"] for s in ours], [0, 2])
        self.assertEqual([s["volume_mm3"] for s in ours], [100.0, 300.0])
        self.assertEqual(ours[1]["bbox"], [[0, 0, 0], [3, 1, 1]])


if __name__ == "__main__":
    unittest.main()
